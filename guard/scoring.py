"""Spam score and the release decision.

The guard works in four steps:  1 DETECT -> 2 SCORE -> 3 NOTIFY -> 4 RELEASE

SCORE (0-100): how much unwanted traffic for the old owner still reaches the number, from delivery attempts only.
  For each sender still trying to reach the number:
      sender_risk = category_weight x recency x activity
        recency  = 0.5 ** (days since its last attempt / HALF_LIFE)   -> fades when it goes quiet
        activity = min(1, 0.6 + 0.1 x attempts in the last 30 days)   -> busier senders count more
  combined like independent risks:  score = 100 x (1 - product(1 - sender_risk))
  One active advertiser gives about 35; an advertiser + a debt collector about 60.

RELEASE (conservative): all must hold before the shop can sell the number
  - score < GREEN_BELOW
  - quarantine >= minimum, which grows with how long the old owner used the number
    (a long-used number is on more contact lists, some of which may be silent for now)
  - no marketing or debt-collection attempt for the quiet period
  - premium numbers also need a human reviewer's approval
"""
import zlib
from collections import defaultdict

from .categories import CATEGORIES, HIGH_RISK

HALF_LIFE = 14
GREEN_BELOW = 5            # conservative: a wrong green means spam for a paying customer
RED_FROM = 40
BASE_QUARANTINE_DAYS = 30
BASE_QUIET_DAYS = 14
FIXED_RULE_DAYS = 90       # CST National Numbering Plan (RR08, 2024), clause 2.2.5.2: three-month hold before resale

# Who stops after a notice, and how fast (mock behaviour)
IGNORE_NOTICE_PCT = 4      # assumption: share of senders that never act on a notice (the number stays held)
NEVER = 10_000


def thresholds(number):
    """Per-number release thresholds from the extra risk signals."""
    tenure = float(number.get("tenure_years", 0))
    return {
        "min_quarantine": BASE_QUARANTINE_DAYS + min(30, round(3 * tenure)),
        "quiet_days": BASE_QUIET_DAYS,
        "needs_review": bool(number.get("premium")),
    }


def notice_channel(category, sender_type):
    """How a sender learns that the number was cancelled."""
    if sender_type == "alphanumeric" or category in ("debt", "marketing"):
        return "operator notice"        # registered senders get an automatic notice from the operator
    if category == "personal":
        return "old owner tells them"
    return "old owner updates it"


_LAG = {}


def stop_lag(number_id, sender, channel):
    """Mock (assumption): days a sender keeps trying after the notices go out."""
    key = (number_id, sender, channel)
    if key not in _LAG:
        h = zlib.crc32(f"{number_id}|{sender}".encode())
        if number_id != "DEMO" and zlib.crc32(f"ignore|{number_id}|{sender}".encode()) % 100 < IGNORE_NOTICE_PCT:
            _LAG[key] = NEVER              # this sender ignores the notice
        elif channel == "operator notice":
            _LAG[key] = 2 + h % 6          # 2-7 days
        elif channel == "old owner updates it":
            _LAG[key] = 5 + h % 11         # 5-15 days
        else:
            _LAG[key] = 10 + h % 16        # 10-25 days
    return _LAG[key]


def visible_events(number, events, day, notified):
    """Events up to `day`, minus attempts a sender would no longer make after being notified."""
    out = []
    for e in events:
        if e["day"] > day or e["day"] <= number["cancel_day"]:
            continue
        if notified is not None:
            lag = stop_lag(number["id"], e["sender"], notice_channel(e["category"], e["sender_type"]))
            if e["day"] > notified + lag:
                continue
        out.append(e)
    return out


def score_number(number, events, day, notified=None, approved=False, with_events=False):
    """events: this number's events, each with 'category'. Returns the full assessment."""
    if notified is not None and notified > day:
        notified = None
    evs = visible_events(number, events, day, notified)
    by_sender = defaultdict(list)
    for e in evs:
        by_sender[e["sender"]].append(e)

    senders, keep = [], 1.0
    for sender, items in by_sender.items():
        cat = items[-1]["category"]
        last = max(e["day"] for e in items)
        n30 = sum(1 for e in items if e["day"] > day - 30)
        recency = 0.5 ** ((day - last) / HALF_LIFE)
        activity = min(1.0, 0.6 + 0.1 * n30)
        risk = CATEGORIES[cat]["weight"] * recency * activity
        keep *= (1 - risk)
        channel = notice_channel(cat, items[-1]["sender_type"])
        senders.append({"sender": sender, "sender_name": items[-1].get("sender_name", sender),
                        "category": cat, "engine": items[-1].get("engine"),
                        "sms": sum(1 for e in items if e["type"] == "sms"),
                        "calls": sum(1 for e in items if e["type"] == "call"),
                        "last_day": last, "days_since": day - last, "risk": round(100 * risk, 1),
                        "channel": channel,
                        "notice": None if notified is None else
                                  ("stopped" if day > notified + stop_lag(number["id"], sender, channel)
                                   else "still trying")})
    senders.sort(key=lambda s: -s["risk"])
    score = round(100 * (1 - keep), 1)

    t = thresholds(number)
    quarantine = day - number["cancel_day"]
    last_high = max((e["day"] for e in evs if e["category"] in HIGH_RISK), default=None)
    quiet = last_high is None or day - last_high >= t["quiet_days"]

    reasons = []
    if score >= GREEN_BELOW:
        reasons.append(f"spam score {score} (needs < {GREEN_BELOW})")
    if quarantine < t["min_quarantine"]:
        reasons.append(f"quarantine {quarantine} of {t['min_quarantine']} days")
    if not quiet:
        reasons.append(f"last spam or collection attempt {day - last_high} days ago (needs {t['quiet_days']} quiet days)")
    clean = not reasons
    if clean and t["needs_review"] and not approved:
        status = "review"
    elif clean:
        status = "green"
    else:
        status = "red" if score >= RED_FROM else "amber"

    linked = [s for s in senders if s["category"] != "unknown" and s["risk"] >= 1]
    steps = {"detect": bool(evs), "score": True, "notify": notified is not None,
             "release": status == "green"}
    extra = {"_events": evs} if with_events else {}
    return {**extra, "score": score, "status": status, "releasable": status == "green", "clean": clean,
            "reasons": reasons, "quarantine_days": quarantine, "thresholds": t, "senders": senders,
            "linked": linked, "attempts_seen": len(evs), "notified_day": notified, "steps": steps,
            "sold_under_fixed_rule": quarantine >= FIXED_RULE_DAYS}
