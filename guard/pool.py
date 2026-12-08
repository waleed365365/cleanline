"""The number pool: loads the synthetic data, classifies senders, and answers the dashboard's questions."""
import json
import statistics
import threading
from collections import Counter, defaultdict
from pathlib import Path

from . import mock_data
from .ai import AIUnavailable, ClaudeAI, cache_key
from .categories import CATEGORIES, CATEGORY_KEYS
from .classifier import classify_sender
from .mock_data import DEMO_DAYS, day_to_date, mask_sender
from .registry import lookup
from .scoring import (FIXED_RULE_DAYS, GREEN_BELOW, notice_channel, score_number, stop_lag)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SENSITIVE = ("marketing", "debt")       # the spam and collection attempts a new owner must never receive
NOT_LINKS = ("unknown",)


def _load():
    nf, ef = DATA_DIR / "mock_numbers.json", DATA_DIR / "mock_events.json"
    if not (nf.exists() and ef.exists()):
        return mock_data.write()
    return json.loads(nf.read_text(encoding="utf-8")), json.loads(ef.read_text(encoding="utf-8"))


def mask_msisdn(msisdn):
    return msisdn[:3] + "•••" + msisdn[-4:]


class Pool:
    def __init__(self, start_ai=True):
        self.numbers, self.raw_events = _load()
        self.by_id = {n["id"]: n for n in self.numbers}
        self.by_msisdn = {n["msisdn"]: n for n in self.numbers}
        self.claude = ClaudeAI()
        self.lock = threading.Lock()
        self.version = 0
        self._sim = None
        self.stats = self._sender_stats()
        self.reset()
        self.reclassify()
        if start_ai and self.claude.live:
            threading.Thread(target=self._run_ai, daemon=True).start()

    # --- 1. DETECT: who is trying to reach each number (metadata only) ---------------
    def _sender_stats(self):
        stats = {}
        for e in self.raw_events:
            s = stats.setdefault(e["sender"], {"sender": e["sender"], "sender_type": e["sender_type"],
                                               "sms": 0, "calls": 0})
            s["sms" if e["type"] == "sms" else "calls"] += 1
        return stats

    def reclassify(self):
        # private mobiles are only counted: they are never sent to the AI
        labels = {sid: classify_sender(sid, s["sender_type"], s["sms"], s["calls"],
                                       None if s["sender_type"] == "mobile" else self.claude)
                  for sid, s in self.stats.items()}
        events, first_linked, engines = defaultdict(list), {}, Counter()
        for e in self.raw_events:
            c = labels[e["sender"]]
            engines[c["engine"]] += 1
            events[e["number_id"]].append({"id": e["id"], "day": e["day"], "ts": e["ts"], "type": e["type"],
                                           "sender": e["sender"], "sender_type": e["sender_type"], **c})
            if c["category"] not in NOT_LINKS and e["number_id"] not in first_linked:
                first_linked[e["number_id"]] = e["day"]
        with self.lock:
            self.labels, self.events, self.first_linked = labels, events, first_linked
            self.engine_counts = dict(engines)
            self.version += 1

    def _ai_items(self):
        return [{"key": cache_key(sid), **s} for sid, s in self.stats.items()
                if not lookup(sid) and s["sender_type"] != "mobile"]

    def _run_ai(self):
        self.claude.classify_all(self._ai_items(), on_progress=self.reclassify)
        self.reclassify()

    def engine_info(self):
        ai = self.claude.info()
        return {"claude_status": self.claude.status, "model": ai["model_fast"], **ai,
                "attempts_by_engine": self.engine_counts, "unregistered_senders": len(self._ai_items()),
                "ai_cached": len(self.claude.cache)}

    # --- live stream helpers ---------------------------------------------------------
    def event_visible(self, e, label):
        """Would this attempt still be made, given the notices sent so far?"""
        n = self.by_id[e["number_id"]]
        if e["day"] <= n["cancel_day"]:
            return False
        nd = self.notified_day(e["number_id"])
        if nd is None:
            return True
        return e["day"] <= nd + stop_lag(n["id"], e["sender"], notice_channel(label["category"], e["sender_type"]))

    def feed_item(self, e):
        label = self.labels[e["sender"]]
        n = self.by_id[e["number_id"]]
        return {"id": e["id"], "ts": e["ts"], "day": e["day"], "type": e["type"], "number_id": n["id"],
                "msisdn_masked": mask_msisdn(n["msisdn"]), "sender": mask_sender(e["sender"]),
                "sender_name": label["sender_name"], "sender_type": e["sender_type"],
                "category": label["category"], "engine": label["engine"], "reason": label.get("reason")}

    def is_unknown_sender(self, sender):
        s = self.stats[sender]
        return not lookup(sender) and s["sender_type"] != "mobile"

    def resolve_live(self, senders):
        """Classify unknown senders that just appeared in the stream. Claude if live, else cache or rules."""
        todo = [{"key": cache_key(s), **self.stats[s]} for s in senders if not self.claude.get(s)]
        if todo and self.claude.live:
            try:
                result = self.claude.classify_batch(todo)
                with self.claude._lock:
                    self.claude.cache.update(result)
                    self.claude._save_cache()
                self.reclassify()
            except AIUnavailable:
                pass                          # the rules label stays
        return {mask_sender(s): {k: self.labels[s].get(k) for k in ("category", "engine", "confidence", "reason")}
                for s in senders}

    # --- 3. NOTIFY ------------------------------------------------------------------
    def reset(self):
        self.notified, self.approved, self.auto_from = {}, set(), None

    def notified_day(self, number_id):
        if number_id in self.notified:
            return self.notified[number_id]
        if self.auto_from is not None and number_id in self.first_linked:
            return max(self.auto_from, self.first_linked[number_id] + 1)   # notice the day after detection
        return None

    def notify(self, number_id, day):
        self.notified.setdefault(number_id, day)
        return self.notified[number_id]

    def set_auto(self, on, day):
        self.auto_from = day if on else None

    def approve(self, number_id):
        self.approved.add(number_id)

    # --- 2. SCORE and 4. RELEASE -------------------------------------------------------
    def assess(self, number_id, day, with_events=False):
        n = self.by_id[number_id]
        return score_number(n, self.events.get(number_id, []), day, notified=self.notified_day(number_id),
                            approved=number_id in self.approved, with_events=with_events)

    def pool(self, day):
        rows, summary = [], {"red": 0, "amber": 0, "review": 0, "green": 0}
        risky_fixed, linked_total, notices_sent = 0, 0, 0
        for n in self.numbers:
            a = self.assess(n["id"], day)
            summary[a["status"]] += 1
            linked_total += len(a["linked"])
            notices_sent += a["notified_day"] is not None
            if a["sold_under_fixed_rule"] and not a["clean"]:
                risky_fixed += 1
            rows.append({"id": n["id"], "msisdn": n["msisdn"], "score": a["score"], "status": a["status"],
                         "quarantine_days": a["quarantine_days"], "notified": a["notified_day"] is not None,
                         "top": [s["category"] for s in a["senders"][:4] if s["risk"] >= 1],
                         "linked": len(a["linked"]), "attempts": a["attempts_seen"],
                         "premium": bool(n.get("premium")), "demo": n.get("demo", False),
                         "tenure_years": n.get("tenure_years"),
                         "plan": n.get("plan"), "cancel_date": n.get("cancel_date"),
                         "profile": n.get("profile"),      # synthetic answer key, for the demo filter only
                         "needs_review": a["thresholds"]["needs_review"]})
        order = {"red": 0, "amber": 1, "review": 2, "green": 3}
        rows.sort(key=lambda r: (order[r["status"]], -r["score"], r["id"]))
        return {"day": day, "date": day_to_date(day), "numbers": rows, "summary": summary, "total": len(rows),
                # headline: how many of the pool would still be linked on the day the fixed hold sells them (simulated);
                # past_fixed_hold_linked_now is the live count of numbers already past that day and still linked
                "risky_under_fixed_rule": self.simulation()["summary"]["fixed_rule_sold_linked"],
                "past_fixed_hold_linked_now": risky_fixed, "fixed_rule_days": FIXED_RULE_DAYS,
                "linked_found": linked_total, "notified": notices_sent, "auto_notify": self.auto_from is not None,
                "avg_days_to_clean": self.simulation()["summary"]["avg_days_to_clean"]}

    def history(self, number_id, day):
        n = self.by_id[number_id]
        start = max(0, n["cancel_day"] + 1)
        return [{"day": d, "score": self.assess(number_id, d)["score"]} for d in range(start, day + 1, 2)]

    def detail(self, number_id, day):
        n = self.by_id[number_id]
        a = self.assess(number_id, day, with_events=True)
        evs = a.pop("_events")
        timeline = [{**e, "sender": mask_sender(e["sender"])} for e in evs if e["day"] <= day][-40:][::-1]
        for s in a["senders"]:
            s["sender"] = mask_sender(s["sender"])        # private mobiles never leave the server unmasked
        sender_days = defaultdict(list)
        for e in evs:
            sender_days[e["sender_name"]].append(e["day"])
        top = [s["sender_name"] for s in a["senders"][:8]]
        return {"id": n["id"], "msisdn": n["msisdn"], "cancel_day": n["cancel_day"], "cancel_date": n["cancel_date"],
                "day": day, "date": day_to_date(day),
                "tenure_years": n.get("tenure_years"),
                "premium": n.get("premium"), "plan": n.get("plan"), "approved": number_id in self.approved, **a,
                "timeline": timeline, "sender_days": {k: sender_days[k] for k in top},
                "history": self.history(number_id, day),
                "explain": explain_template(a), "notices": notices(n, a)}

    def shop(self, day):
        out = []
        for n in self.numbers:
            a = self.assess(n["id"], day)
            if a["releasable"]:
                out.append({"id": n["id"], "msisdn": n["msisdn"], "score": a["score"],
                            "quarantine_days": a["quarantine_days"], "premium": n.get("premium")})
        out.sort(key=lambda r: r["score"])
        return {"day": day, "for_sale": out, "held_back": len(self.numbers) - len(out)}

    # --- Claude jobs 2 and 3 for one number -----------------------------------------------
    def ai_number(self, number_id, day):
        """Claude's explanation and notices for one number, with the offline templates as fallback."""
        n = self.by_id[number_id]
        a = self.assess(number_id, day)
        out = {"explain": {**explain_template(a), "engine": "template"}, "notices": None, "error": None}
        base = notices(n, a)
        if base:
            out["notices"] = {**base, "engine": "template"}
        t = a["thresholds"]
        try:
            ex = self.claude.call("explain", {
                "number_ending": n["msisdn"][-4:], "status": a["status"], "score": a["score"],
                "gate_reasons": a["reasons"], "quarantine_days": a["quarantine_days"],
                "min_quarantine_days": t["min_quarantine"], "quiet_days_required": t["quiet_days"],
                "needs_human_review": t["needs_review"], "notices_sent": a["notified_day"] is not None,
                "tenure_years": n.get("tenure_years"),
                "premium": bool(n.get("premium")),
                "senders": [{"name": s["sender_name"], "category": s["category"], "sms_attempts": s["sms"],
                             "call_attempts": s["calls"], "days_since_last": s["days_since"], "risk": s["risk"],
                             "after_notice": s["notice"]} for s in a["senders"][:6]]})
            out["explain"] = {"ar": ex["ar"], "en": ex["en"], "engine": "claude"}
            if base:
                nt = self.claude.call("notices", {
                    "number_ending": n["msisdn"][-4:], "cancelled_on": n["cancel_date"],
                    "organisations_to_notify": [s["sender"] for s in base["to_senders"]],
                    "services_for_owner_to_update": base["owner_services"]})
                out["notices"] = {**base, "sender_text": nt["sender_notice_en"],
                                  "sender_text_ar": nt["sender_notice_ar"], "owner_ar": nt["owner_ar"],
                                  "owner_en": nt["owner_en"], "engine": "claude"}
        except AIUnavailable as exc:
            out["error"] = str(exc)
        return out

    # --- analysis view ----------------------------------------------------------------
    def analytics(self, day):
        status = {"red": 0, "amber": 0, "review": 0, "green": 0}
        by_day = {c: [0] * (day + 1) for c in CATEGORY_KEYS}
        by_cat, senders_by_cat = Counter(), defaultdict(set)
        score_bins = [0] * 10
        today, today_sensitive, detected, notified_n = 0, 0, 0, 0
        stopped, trying, sender_notices = 0, 0, 0
        before, after, effect_n = 0, 0, 0
        unknown = Counter()
        for n in self.numbers:
            a = self.assess(n["id"], day, with_events=True)
            status[a["status"]] += 1
            score_bins[min(9, int(a["score"] // 10))] += 1
            detected += bool(a["linked"]) or any(s["category"] not in NOT_LINKS for s in a["senders"])
            nd = a["notified_day"]
            notified_n += nd is not None
            for s in a["senders"]:
                senders_by_cat[s["category"]].add(s["sender"])
                if s["notice"] == "stopped":
                    stopped += 1
                elif s["notice"] == "still trying":
                    trying += 1
                if nd is not None and s["channel"] == "operator notice" and s["category"] not in NOT_LINKS:
                    sender_notices += 1
                if s["category"] == "unknown" and s["engine"] != "registry":
                    unknown[s["sender_name"]] += s["sms"] + s["calls"]
            measure = nd is not None and nd + 21 <= day
            effect_n += measure
            for e in a["_events"]:
                c = e["category"]
                by_cat[c] += 1
                if 0 <= e["day"] <= day:
                    by_day[c][e["day"]] += 1
                if e["day"] == day:
                    today += 1
                    today_sensitive += c in SENSITIVE
                if measure:
                    if nd - 14 < e["day"] <= nd:
                        before += 1
                    elif nd + 7 < e["day"] <= nd + 21:
                        after += 1
        sim = self.simulation()["summary"]
        done = stopped + trying
        return {
            "day": day, "date": day_to_date(day),
            "kpis": {"in_quarantine": len(self.numbers), **status,
                     "attempts_today": today, "sensitive_today": today_sensitive,
                     "numbers_notified": notified_n, "sender_notices": sender_notices,
                     "senders_stopped_pct": round(100 * stopped / done) if done else None,
                     "senders_stopped": stopped, "senders_still_trying": trying,
                     "released_clean": status["green"],
                     "fixed_rule_sold_linked": sim["fixed_rule_sold_linked"],
                     "fixed_rule_sold_linked_pct": sim["fixed_rule_sold_linked_pct"],
                     "avg_days_to_clean": sim["avg_days_to_clean"], "fixed_rule_days": FIXED_RULE_DAYS},
            "attempts_by_day": {"days": list(range(day + 1)), "series": by_day},
            "attempts_by_category": {c: by_cat.get(c, 0) for c in CATEGORY_KEYS},
            "senders_by_category": {c: len(senders_by_cat.get(c, ())) for c in CATEGORY_KEYS},
            "score_distribution": {"bins": [f"{i * 10}-{i * 10 + 9}" for i in range(10)], "counts": score_bins},
            "funnel": {"detect": detected, "score": len(self.numbers), "notify": notified_n,
                       "release": status["green"]},
            "notice_effect": {"numbers": effect_n, "before_14d": before, "after_8_21d": after,
                              "drop_pct": round(100 * (1 - after / before)) if before else None},
            "top_unknown_senders": [{"sender": s, "attempts": c} for s, c in unknown.most_common(8)],
        }

    def _first_clean_day(self, n, evs, notified):
        """First day the release gate is satisfied (ignoring reviewer sign-off), or None in the window."""
        clean = lambda d: score_number(n, evs, d, notified=notified)["clean"]
        start, hit = n["cancel_day"] + 1, None
        for d in range(start, DEMO_DAYS + 1, 5):
            if clean(d):
                hit = d
                break
        if hit is None:
            return None
        while hit > start and clean(hit - 1):
            hit -= 1
        return hit

    def simulation(self):
        """Policy comparison on the whole pool: today's fixed hold vs CleanLine (notice at detection).

        SIMULATED on synthetic data. Sender behaviour after a notice is an assumption (scoring.stop_lag).
        """
        if self._sim and self._sim[0] == self.version:
            return self._sim[1]
        version, rows = self.version, []
        for n in self.numbers:
            evs = self.events.get(n["id"], [])
            fixed = score_number(n, evs, n["cancel_day"] + FIXED_RULE_DAYS)
            nd = self.first_linked[n["id"]] + 1 if n["id"] in self.first_linked else None
            rel = self._first_clean_day(n, evs, nd)
            rows.append({"id": n["id"], "linked_at_fixed_rule": not fixed["clean"],
                         "score_at_fixed_rule": fixed["score"],
                         "guard_days_to_clean": None if rel is None else rel - n["cancel_day"],
                         "needs_review": fixed["thresholds"]["needs_review"]})
        days = [r["guard_days_to_clean"] for r in rows if r["guard_days_to_clean"] is not None]
        linked = sum(r["linked_at_fixed_rule"] for r in rows)
        edges = list(range(0, 256, 15))
        hist = [sum(1 for d in days if lo < d <= lo + 15) for lo in edges[:-1]]
        summary = {
            "numbers": len(rows), "fixed_rule_days": FIXED_RULE_DAYS,
            "fixed_rule_sold_linked": linked, "fixed_rule_sold_linked_pct": round(100 * linked / len(rows)),
            "guard_clean_in_window": len(days), "guard_never_clean_in_window": len(rows) - len(days),
            "avg_days_to_clean": round(statistics.mean(days), 1) if days else None,
            "median_days_to_clean": statistics.median(days) if days else None,
            "clean_before_fixed_rule": sum(1 for d in days if d < FIXED_RULE_DAYS),
            "held_longer_than_fixed_rule": sum(1 for d in days if d > FIXED_RULE_DAYS) + len(rows) - len(days),
            "need_reviewer": sum(r["needs_review"] for r in rows),
            "histogram": {"bins": [f"{lo + 1}-{lo + 15}" for lo in edges[:-1]], "counts": hist},
            "note": "Simulated on synthetic data; sender response to notices is an assumption.",
        }
        out = {"summary": summary, "numbers": rows}
        self._sim = (version, out)
        return out

    # --- Claude job 4: pool analyst (aggregates only) -------------------------------------
    def insight_aggregates(self, day):
        a = self.analytics(day)
        lo = max(0, day - 29)
        prev_lo = max(0, lo - 30)
        last30 = {c: sum(v[lo:]) for c, v in a["attempts_by_day"]["series"].items()}
        prev30 = {c: sum(v[prev_lo:lo]) for c, v in a["attempts_by_day"]["series"].items()}
        s = self.simulation()["summary"]
        return {"day": day, "numbers_in_quarantine": a["kpis"]["in_quarantine"],
                "by_status": {k: a["kpis"][k] for k in ("red", "amber", "review", "green")},
                "attempts_last_30_days_by_category": last30, "attempts_previous_30_days_by_category": prev30,
                "numbers_notified": a["kpis"]["numbers_notified"],
                "senders_stopped_after_notice_pct": a["kpis"]["senders_stopped_pct"],
                "notice_effect": a["notice_effect"], "top_unknown_senders": a["top_unknown_senders"],
                "policy_simulation": {k: s[k] for k in ("fixed_rule_days", "fixed_rule_sold_linked",
                                                        "fixed_rule_sold_linked_pct", "avg_days_to_clean",
                                                        "clean_before_fixed_rule", "held_longer_than_fixed_rule",
                                                        "need_reviewer")}}

    def insight(self, day):
        agg = self.insight_aggregates(day)
        try:
            r = self.claude.call("insight", agg)
            return {"engine": "claude", "findings": r["findings"][:3], "action": r["action"], "aggregates": agg}
        except AIUnavailable as exc:
            return {"engine": "rules", "error": str(exc), **insight_rules(agg), "aggregates": agg}

    # --- analyst chat: questions about the pool, answered from metadata only ---------------
    def chat_facts(self, day, number_id=None):
        """Everything the analyst may use: pool aggregates plus the open number. No message content."""
        facts = {"pool": self.insight_aggregates(day), "date": day_to_date(day),
                 "release_rules": {"release_when_score_below": GREEN_BELOW, "fixed_rule_days": FIXED_RULE_DAYS,
                                   "note": "marketing and debt-collection senders must stay quiet first"}}
        if number_id in self.by_id:
            n, a = self.by_id[number_id], self.assess(number_id, day)
            facts["open_number"] = {
                "number": mask_msisdn(n["msisdn"]), "cancelled_on": n["cancel_date"], "score": a["score"],
                "status": a["status"], "release_gate_reasons": a["reasons"], "days_in_quarantine": a["quarantine_days"],
                "thresholds": a["thresholds"], "notified_on_day": a["notified_day"],
                "premium": n.get("premium"), "tenure_years": n.get("tenure_years"),
                "senders": [{"sender": s["sender_name"], "category": s["category"], "sms_attempts": s["sms"],
                             "call_attempts": s["calls"], "days_since_last_attempt": s["days_since"],
                             "risk": s["risk"]} for s in a["senders"][:8]]}
        return facts

    def chat(self, question, day, number_id=None, history=None, dry=False):
        facts = self.chat_facts(day, number_id)
        offline = chat_rules(question, facts, self.assess(number_id, day) if number_id in self.by_id else None)
        if dry:                       # the hosted build asks its own Claude proxy and keeps this as fallback
            return {"facts": facts, "offline": offline, "engine": "rules"}
        try:
            return {"answer": self.claude.chat(question, facts, history), "engine": "claude",
                    "model": self.claude.info()["model_fast"]}
        except AIUnavailable as exc:
            return {"answer": offline, "engine": "rules", "error": str(exc)}

    # --- CAMARA-style recycled-number check (mock) ---------------------------------------------
    def recycling_check(self, phone, specified_date):
        """Has the subscriber of this number changed since `specified_date` (YYYY-MM-DD)?"""
        msisdn = phone.replace("+966", "0").replace(" ", "")
        n = self.by_msisdn.get(msisdn)
        return {"phoneNumberRecycled": bool(n and n["cancel_date"] > specified_date)}


def explain_template(a):
    """Offline two-line explanation of a number's status (Arabic + English)."""
    names = [s["sender_name"] for s in a["linked"][:3]]
    en_names = ", ".join(x.split(" / ")[0] for x in names) or "no known sender"
    ar_names = "، ".join(x.split(" / ")[-1] for x in names) or "لا توجد جهات معروفة"
    t, st = a["thresholds"], a["status"]
    if st == "green":
        return {"en": f"Green: score {a['score']}/100 and no spam or collection attempt for {t['quiet_days']} days.\n"
                      "Released to the shop with a clean-number guarantee.",
                "ar": f"أخضر: الدرجة {a['score']} من 100 ولا رسائل مزعجة ولا اتصالات تحصيل منذ {t['quiet_days']} يوماً.\n"
                      "أُفرج عنه للمتجر مع ضمان الرقم النظيف."}
    if st == "review":
        return {"en": "All release checks passed, but this is a premium number.\n"
                      "A reviewer must approve it before it goes on sale.",
                "ar": "اجتاز الرقم كل شروط الإفراج، لكنه رقم مميز.\n"
                      "يحتاج موافقة موظف المراجعة قبل عرضه للبيع."}
    word_en, word_ar = ("Red", "أحمر") if st == "red" else ("Amber", "برتقالي")
    step_en = ("Wait until the notified senders stop and stay quiet" if a["notified_day"] is not None
               else "Send the notices, then wait until the spam and collection attempts stay quiet")
    step_ar = ("ننتظر حتى تتوقف الجهات المبلَّغة وتبقى صامتة" if a["notified_day"] is not None
               else "أرسل التبليغات ثم انتظر حتى تتوقف الرسائل المزعجة واتصالات التحصيل")
    return {"en": f"{word_en}: score {a['score']}/100. Still trying to reach the previous owner: {en_names}.\n"
                  f"{step_en} for {t['quiet_days']} days (minimum hold {t['min_quarantine']} days).",
            "ar": f"{word_ar}: الدرجة {a['score']} من 100. ما زالت تحاول الوصول لصاحب الرقم السابق: {ar_names}.\n"
                  f"{step_ar} لمدة {t['quiet_days']} يوماً (أقل مدة حجز {t['min_quarantine']} يوماً)."}


def chat_rules(question, facts, assessment=None):
    """Offline answer for the analyst chat: no model, just the same facts put into sentences."""
    ar = any("\u0600" <= ch <= "\u06ff" for ch in str(question))
    lang = "ar" if ar else "en"
    lines = []
    if assessment is not None:
        o = facts["open_number"]
        lines.append((f"الرقم {o['number']}:" if ar else f"Number {o['number']}:") + " " + explain_template(assessment)[lang])
    else:
        r = insight_rules(facts["pool"])
        lines += [f["%s" % lang] for f in r["findings"]]
        lines.append(("الإجراء المقترح: " if ar else "Suggested action: ") + r["action"][lang])
    lines.append("(إجابة من القواعد المحلية بدون Claude: تلخّص أرقام اللوحة ولا تفهم السؤال نفسه.)" if ar else
                 "(Offline rules answer, no Claude: it summarises the dashboard figures and does not read the question itself.)")
    return "\n".join(lines)


def insight_rules(agg):
    """Offline pool findings from the same aggregates Claude would get."""
    p, st = agg["policy_simulation"], agg["by_status"]
    last = agg["attempts_last_30_days_by_category"]
    sens = sum(last.get(c, 0) for c in SENSITIVE)
    total = sum(last.values()) or 1
    eff = agg["notice_effect"]
    f = [{"en": f"{p['fixed_rule_sold_linked']} of {agg['numbers_in_quarantine']} numbers "
                f"({p['fixed_rule_sold_linked_pct']}%) would still get the old owner's unwanted messages on day {p['fixed_rule_days']}, "
                "when today's fixed hold would sell them (simulated).",
          "ar": f"{p['fixed_rule_sold_linked']} من {agg['numbers_in_quarantine']} رقماً "
                f"({p['fixed_rule_sold_linked_pct']}٪) ستبقى تستقبل رسائل مزعجة تخص صاحبها السابق في اليوم {p['fixed_rule_days']} "
                "عندما تبيعها قاعدة الحجز الثابتة (محاكاة)."},
         {"en": f"Marketing and debt-collection senders made {sens} of the last 30 days' {total} attempts "
                f"({round(100 * sens / total)}%): these are the ones a new owner must never receive.",
          "ar": f"جهات التسويق والتحصيل أجرت {sens} من {total} محاولة في آخر 30 يوماً "
                f"({round(100 * sens / total)}٪)، وهي التي يجب ألا تصل للعميل الجديد."}]
    if eff["drop_pct"] is not None:
        f.append({"en": f"After a notice, attempts on {eff['numbers']} notified numbers fell {eff['drop_pct']}% "
                        f"({eff['before_14d']} before, {eff['after_8_21d']} after; simulated sender response).",
                  "ar": f"بعد التبليغ انخفضت المحاولات على {eff['numbers']} رقماً بنسبة {eff['drop_pct']}٪ "
                        f"({eff['before_14d']} قبل، {eff['after_8_21d']} بعد؛ استجابة الجهات محاكاة)."})
    else:
        f.append({"en": f"{st['red']} numbers are red and {agg['numbers_notified']} have notices sent: "
                        "most of the pool is still waiting for step 3.",
                  "ar": f"{st['red']} رقماً أحمر و{agg['numbers_notified']} فقط أُرسلت لها تبليغات: "
                        "أغلب الأرقام تنتظر الخطوة الثالثة."})
    top = agg["top_unknown_senders"][:3]
    if agg["numbers_notified"] < st["red"] + st["amber"]:
        action = {"en": "Turn on auto-notify so every linked number gets its notices the day after detection.",
                  "ar": "فعّل التبليغ التلقائي ليصل التبليغ لكل رقم مرتبط في اليوم التالي للرصد."}
    elif top:
        names = ", ".join(t["sender"] for t in top)
        action = {"en": f"Review the unknown senders with the most attempts ({names}) and add them to the registry.",
                  "ar": f"راجع الجهات غير المعروفة الأكثر محاولات ({names}) وأضفها لسجل المرسلين."}
    else:
        action = {"en": f"Clear the reviewer queue: {st['review']} clean numbers are waiting for sign-off.",
                  "ar": f"أنجز قائمة المراجعة: {st['review']} رقماً نظيفاً ينتظر الموافقة."}
    return {"findings": f, "action": action}


def notices(number, a):
    """The notices step 3 sends: one per registered sender, and one to the old owner (offline template)."""
    tail, date = number["msisdn"][-4:], number.get("cancel_date", "")
    linked = [s for s in a["senders"] if s["category"] not in NOT_LINKS
              and (s["risk"] >= 1 or a["notified_day"] is not None)]
    if not linked:
        return None
    to_senders = [s for s in linked if s["channel"] == "operator notice"]
    for_owner = sorted({s["sender_name"] for s in linked if s["channel"] == "old owner updates it"}
                       | {s["sender_name"] for s in to_senders if s["category"] not in SENSITIVE})
    ar_list = "، ".join(x.split(" / ")[-1] for x in for_owner) or "-"
    en_list = ", ".join(x.split(" / ")[0] for x in for_owner) or "-"
    return {
        "sent": a["notified_day"] is not None, "day": a["notified_day"],
        "to_senders": [{"sender": s["sender_name"], "category": s["category"], "status": s["notice"]}
                       for s in to_senders],
        "owner_services": [x.split(" / ")[0] for x in for_owner],
        "sender_text": (f"Number ending {tail} was cancelled by its subscriber on {date} and will be reassigned "
                        "to a new customer. Please remove it from the customer's record and stop sending adverts, "
                        "messages or collection calls to it."),
        "sender_text_ar": (f"نفيدكم بأن الرقم المنتهي بـ {tail} أُلغي من قِبل مشتركه بتاريخ {date} وسيُعاد "
                           "تخصيصه لعميل جديد. نأمل حذفه من سجل العميل وإيقاف الإعلانات والرسائل "
                           "واتصالات التحصيل إليه."),
        "owner_ar": (f"عميلنا العزيز، رقمك السابق المنتهي بـ {tail} سيُعاد إصداره لعميل جديد. "
                     f"ما زالت هذه الجهات تحاول الوصول إليه: {ar_list}. "
                     "حدّث رقم جوالك لديها لتصلك رسائلها. أبلغنا الجهات المسجلة بإلغاء الرقم، "
                     "ولن نبيعه حتى تتوقف المحاولات."),
        "owner_en": (f"Your old number ending {tail} will be reissued to a new customer. These services are "
                     f"still trying to reach it: {en_list}. Please update your number with them. We have told "
                     "the registered senders the number is cancelled, and we will not resell it until the "
                     "attempts stop."),
    }
