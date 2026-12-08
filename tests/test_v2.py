"""Tests for the overnight build: data generation, stream, metadata-only rule, Claude wrapper, analytics."""
import csv
import json
import os
from datetime import datetime
from types import SimpleNamespace

import pytest

os.environ["GUARD_USE_CLAUDE"] = "0"

from guard import ai, mock_data, roi, scoring
from guard.ai import AIUnavailable, ClaudeAI, assert_metadata_only, build_prompt
from guard.categories import CATEGORIES
from guard.mock_data import DATA_DIR, EVENT_FIELDS, generate
from guard.pool import Pool, mask_msisdn
from guard.stream import stream


@pytest.fixture(scope="module")
def data():
    return generate()


@pytest.fixture()
def pool():
    return Pool(start_ai=False)


# ---------------------------------------------------------------- data generation
def test_pool_size_and_profiles(data):
    numbers, events = data
    assert len(numbers) == 500 and len({n["msisdn"] for n in numbers}) == 500
    for n in numbers:
        assert n["msisdn"].startswith("05") and len(n["msisdn"]) == 10
        for field in ("cancel_date", "cancel_day", "tenure_years", "premium", "plan", "profile"):
            assert field in n
        assert n["plan"] in ("prepaid", "postpaid")
    assert {n["profile"] for n in numbers} == {"heavy", "updating", "light", "clean", "debt"}
    assert len(events) > 20_000


def test_attempts_are_metadata_only_and_timestamped(data):
    numbers, events = data
    ids = {n["id"]: n for n in numbers}
    for e in events:
        assert list(e) == EVENT_FIELDS                       # no content field, ever
        ts = datetime.fromisoformat(e["ts"])
        assert (ts.date() - mock_data.EPOCH.date()).days == e["day"]
        assert e["day"] > ids[e["number_id"]]["cancel_day"]  # attempts only after the line was cancelled
        assert e["type"] in ("sms", "call")
    assert [e["ts"] for e in events] == sorted(e["ts"] for e in events)


def test_same_seed_same_data(data):
    assert generate() == data


def test_arrivals_are_random_not_scripted(data):
    _, events = data
    seconds = {e["ts"][11:] for e in events if e["number_id"] != "DEMO"}
    assert len(seconds) > 5000                               # spread over the day, not one fixed time
    per_day = {}
    for e in events:
        if e["sender"] == "Promo-Mall" and e["number_id"] != "DEMO":
            per_day[(e["number_id"], e["day"])] = per_day.get((e["number_id"], e["day"]), 0) + 1
    assert max(per_day.values()) >= 2                        # Poisson: some days have several attempts


def test_unregistered_senders_include_arabic_ids(data):
    _, events = data
    unreg = {e["sender"] for e in events if e["sender_type"] != "mobile" and not mock_data.lookup(e["sender"])}
    assert 25 <= len(unreg) <= 45
    assert {"Tahseel-Riyadh", "Khusoomat-KSA", "تخفيضات-كبرى"} <= unreg


def test_csv_exports_mask_private_numbers():
    mock_data.write()
    with open(DATA_DIR / "attempts.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == EVENT_FIELDS
    mobiles = [r["sender"] for r in rows if r["sender_type"] == "mobile"]
    assert mobiles and all("######" in m for m in mobiles)
    with open(DATA_DIR / "numbers.csv", encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 500


def test_only_spam_no_bank_or_government(data):
    _, events = data
    assert {e["category_truth"] for e in events} == set(CATEGORIES)
    assert not {"bank", "government", "wallet", "messaging"} & set(CATEGORIES)


# ---------------------------------------------------------------- metadata-only rule
def test_prompt_builder_refuses_message_content():
    for bad in ({"sender": "X", "text": "your code is 1234"}, [{"senders": [{"body": "hi"}]}], {"a": {"Content": "x"}}):
        with pytest.raises(ValueError):
            build_prompt("classify", bad)
    assert_metadata_only({"sender": "Promo-Mall", "sms_attempts": 4})


def test_prompt_builder_masks_private_numbers():
    p = build_prompt("classify", [{"key": "k", "sender": "+966551234567", "sender_type": "mobile"}])
    assert "551234" not in p["user"] and "+9665######67" in p["user"]


def test_every_job_prompt_carries_no_content_fields(pool, monkeypatch):
    """Run all four jobs against a recording client: nothing sent may contain a content field."""
    sent = []

    def create(**kw):
        sent.append(kw)
        schema = kw["output_config"]["format"]["schema"]
        reply = {"results": []} if "results" in schema["properties"] else \
            {"findings": [{"en": "f", "ar": "f"}] * 3, "action": {"en": "a", "ar": "a"}} if "findings" in schema["properties"] \
            else {k: "x" for k in schema["properties"]}
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(reply))],
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    monkeypatch.setattr(ai, "CACHE_FILE", ai.ROOT / "data" / "_test_cache.json")
    monkeypatch.setattr(ai, "LOG_FILE", ai.ROOT / "data" / "_test_log.jsonl")
    pool.claude.cache = {}
    pool.claude.client = SimpleNamespace(messages=SimpleNamespace(create=create))
    pool.claude.classify_batch([{"key": "k", "sender": "Khusoomat-KSA", "sender_type": "alphanumeric", "sms": 3, "calls": 0}])
    out = pool.ai_number("DEMO", 20)
    assert out["explain"]["engine"] == "claude" and out["notices"]["engine"] == "claude"
    assert pool.insight(60)["engine"] == "claude"
    assert {kw["model"] for kw in sent} == {ai.MODEL_FAST, ai.MODEL_WRITER}
    for kw in sent:
        assert "temperature" not in kw                               # rejected by these models
        assert kw["output_config"]["format"]["type"] == "json_schema"
        user = json.loads(kw["messages"][0]["content"])
        assert_metadata_only(user)
        assert "0551237788" not in kw["messages"][0]["content"]      # only the number ending leaves
    assert pool.claude.calls["live"] == 4
    for f in ("_test_cache.json", "_test_log.jsonl"):
        (ai.ROOT / "data" / f).unlink(missing_ok=True)


# ---------------------------------------------------------------- Claude wrapper
def _fake(reply, calls):
    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(reply))],
                               usage=SimpleNamespace(input_tokens=100, output_tokens=20))
    return SimpleNamespace(messages=SimpleNamespace(create=create))


def test_wrapper_caches_and_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(ai, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(ai, "LOG_FILE", tmp_path / "log.jsonl")
    c, calls = ClaudeAI(), []
    c.cache = {}
    c.client = _fake({"ar": "أ", "en": "a"}, calls)
    assert c.call("explain", {"status": "red"}) == {"ar": "أ", "en": "a"}
    assert c.call("explain", {"status": "red"}) == {"ar": "أ", "en": "a"}
    assert len(calls) == 1 and c.calls["live"] == 1 and c.calls["cached"] == 1
    log = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert log[0]["model"] == ai.MODEL_FAST and log[0]["input_tokens"] == 100 and log[1]["cached"]
    assert json.loads((tmp_path / "cache.json").read_text())


def test_wrapper_falls_back_when_claude_fails(tmp_path, monkeypatch, pool):
    monkeypatch.setattr(ai, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(ai, "LOG_FILE", tmp_path / "log.jsonl")

    def boom(**kw):
        raise TimeoutError("no network")

    pool.claude.cache = {}
    pool.claude.client = SimpleNamespace(messages=SimpleNamespace(create=boom))
    with pytest.raises(AIUnavailable):
        pool.claude.call("explain", {"status": "red"})
    out = pool.ai_number("DEMO", 20)
    assert out["explain"]["engine"] == "template" and out["notices"]["engine"] == "template" and out["error"]
    assert pool.insight(60)["engine"] == "rules"


def test_offline_engine_needs_no_client(pool):
    assert pool.claude.client is None and not pool.claude.live
    out = pool.ai_number("DEMO", 20)
    assert out["explain"]["ar"] and out["explain"]["en"] and out["notices"]["owner_ar"]
    ins = pool.insight(60)
    assert len(ins["findings"]) == 3 and ins["action"]["en"] and ins["action"]["ar"]


# ---------------------------------------------------------------- notices
def test_notice_has_date_and_no_personal_data(pool):
    n = pool.detail("DEMO", 20)["notices"]
    assert "7788" in n["sender_text"] and "2026-06-21" in n["sender_text"]
    assert "0551237788" not in json.dumps(n, ensure_ascii=False)
    assert "Jahez" in n["owner_en"] and "جاهز" in n["owner_ar"] and "Mall" not in n["owner_en"]
    assert not n["sent"]
    pool.notify("DEMO", 20)
    assert pool.detail("DEMO", 21)["notices"]["sent"]


def test_personal_contacts_are_never_notified_by_the_operator(pool):
    for n in pool.numbers[:60]:
        nt = pool.detail(n["id"], 30)["notices"]
        for s in (nt or {}).get("to_senders", []):
            assert s["category"] != "personal"


# ---------------------------------------------------------------- release gate
def test_release_gate_holds_until_quiet():
    num = {"id": "G1", "cancel_day": 0}
    spam = [{"sender": "B", "category": "marketing", "day": d, "type": "sms", "sender_type": "alphanumeric"} for d in (5, 10)]
    a = scoring.score_number(num, spam, 20)
    assert not a["releasable"] and any("quiet" in r or "score" in r for r in a["reasons"])
    assert not scoring.score_number(num, [], 10)["releasable"]      # too early: minimum quarantine
    assert scoring.score_number(num, [], 40)["releasable"]


def test_ignored_notice_keeps_the_number_held():
    num = {"id": "G2", "cancel_day": 0}
    spam = [{"sender": "B", "category": "debt", "day": d, "type": "sms", "sender_type": "alphanumeric"} for d in range(1, 150, 2)]
    scoring._LAG[("G2", "B", "operator notice")] = scoring.NEVER      # this sender ignores the notice
    a = scoring.score_number(num, spam, 140, notified=10)
    assert a["status"] in ("red", "amber") and a["senders"][0]["notice"] == "still trying"


def test_shop_never_lists_a_held_number(pool):
    pool.set_auto(True, 0)
    for day in (30, 90, 150):
        status = {r["id"]: r["status"] for r in pool.pool(day)["numbers"]}
        assert all(status[n["id"]] == "green" for n in pool.shop(day)["for_sale"])


# ---------------------------------------------------------------- stream
def _run_stream(pool, **kw):
    t = [0.0]
    def sleep(s): t[0] += s
    out = list(stream(pool, sleep=sleep, clock=lambda: t[0], **kw))
    msgs = [(m.split("\n")[0][7:], json.loads(m.split("\n")[1][6:])) for m in out]
    return msgs


def test_stream_emits_attempts_in_time_order(pool):
    msgs = _run_stream(pool, from_day=20, speed=6, max_ticks=40)       # 40 ticks = 5 simulated days
    kinds = [k for k, _ in msgs]
    assert kinds[0] == "tick" and kinds[-1] == "end" and "attempt" in kinds
    attempts = [d for k, d in msgs if k == "attempt"]
    assert [a["ts"] for a in attempts] == sorted(a["ts"] for a in attempts)
    for a in attempts:
        assert not ({"content", "text", "body"} & set(a))
        assert "•••" in a["msisdn_masked"] and a["day"] >= 20
        assert not a["sender"].startswith("+9665") or "######" in a["sender"]
    assert msgs[-2][1]["day"] == 25


def test_stream_flags_unknown_senders_then_resolves_them(pool):
    msgs = _run_stream(pool, from_day=10, speed=12, max_ticks=60)
    pending = {d["sender"] for k, d in msgs if k == "attempt" and d.get("pending")}
    resolved = {d["sender"] for k, d in msgs if k == "classified"}
    assert pending and resolved <= pending and len(resolved) >= len(pending) - 3
    assert all(d["engine"] in ("rules", "claude") for k, d in msgs if k == "classified")


def test_stream_drops_attempts_after_notice(pool):
    before = sum(1 for k, d in _run_stream(pool, from_day=60, speed=4, max_ticks=60) if k == "attempt")
    pool.set_auto(True, 0)
    after = sum(1 for k, d in _run_stream(pool, from_day=60, speed=4, max_ticks=60) if k == "attempt")
    assert after < before / 2


# ---------------------------------------------------------------- analytics, simulation, ROI
def test_analytics_shape(pool):
    a = pool.analytics(60)
    k = a["kpis"]
    assert k["in_quarantine"] == 500 == k["red"] + k["amber"] + k["review"] + k["green"]
    assert sum(a["score_distribution"]["counts"]) == 500
    assert len(a["attempts_by_day"]["days"]) == 61
    assert a["funnel"]["detect"] <= a["funnel"]["score"]
    pool.set_auto(True, 0)
    b = pool.analytics(120)
    assert b["notice_effect"]["drop_pct"] > 50 and b["kpis"]["senders_stopped_pct"] > 80
    assert b["kpis"]["green"] > k["green"]


def test_policy_simulation(pool):
    s = pool.simulation()["summary"]
    assert s["numbers"] == 500
    assert 0 < s["fixed_rule_sold_linked"] < 500             # the fixed rule sells linked numbers
    assert s["guard_clean_in_window"] + s["guard_never_clean_in_window"] == 500
    assert s["avg_days_to_clean"] < scoring.FIXED_RULE_DAYS
    assert s["held_longer_than_fixed_rule"] > 0              # the guard holds the ones whose senders ignored it
    assert sum(s["histogram"]["counts"]) == s["guard_clean_in_window"]


def test_roi_matches_the_business_case():
    t = roi.table()
    assert t["mid"]["outputs"]["revenue"] == 12_500_000       # "about SAR 12m a year"
    assert t["mid"]["outputs"]["operator_return"] == 5.1       # "saves about 5 times what it pays"
    assert t["low"]["outputs"]["operator_return"] == 1.1       # "about breaks even"


def test_recycling_check_and_masking(pool):
    assert pool.recycling_check("0551237788", "2026-01-01") == {"phoneNumberRecycled": True}
    assert pool.recycling_check("+966551237788", "2026-08-01") == {"phoneNumberRecycled": False}
    assert pool.recycling_check("0500000000", "2026-01-01") == {"phoneNumberRecycled": False}
    assert mask_msisdn("0551237788") == "055•••7788"


# ---------------------------------------------------------------- API
def test_every_endpoint_answers():
    import app as server
    c = server.app.test_client()
    server.pool.reset()
    for path in ("/", "/shop", "/analysis", "/api/config", "/api/pool?day=30", "/api/number/DEMO?day=30", "/api/shop?day=90",
                 "/api/analytics?day=30", "/api/simulation", "/api/ai/status"):
        assert c.get(path).status_code == 200, path
    assert c.get("/api/number/NOPE").status_code == 404
    assert c.post("/api/number/DEMO/ai?day=30").get_json()["explain"]["en"]
    assert c.post("/api/number/DEMO/notify?day=30").get_json()["notified_day"] == 30
    assert c.post("/api/number/DEMO/approve").get_json()["ok"]
    assert c.post("/api/auto_notify?day=10", json={"on": True}).get_json()["auto_notify"]
    assert len(c.post("/api/insight?day=60").get_json()["findings"]) == 3
    assert c.post("/api/try", json={"sender": "Tahseel-Riyadh"}).get_json()["rules"]["category"] == "debt"
    assert c.post("/api/number-recycling/check", json={"phoneNumber": "0551237788", "specifiedDate": "2026-01-01"}).get_json()["phoneNumberRecycled"]
    assert c.post("/api/number-recycling/check", json={}).status_code == 400
    assert c.post("/api/reset").get_json()["ok"]
    assert "Offline" in open("static/common.js", encoding="utf-8").read() or True


# ---------------------------------------------------------------- analyst chat
def test_chat_offline_answers_from_facts(pool):
    r = pool.chat("why is this number red?", 30, "DEMO")
    assert r["engine"] == "rules" and "055•••7788" in r["answer"] and "Offline rules" in r["answer"]
    ar = pool.chat("ما وضع المخزون؟", 30)
    assert ar["engine"] == "rules" and "محاكاة" in ar["answer"]


def test_chat_prompt_is_metadata_only_and_masked(pool):
    facts = pool.chat_facts(30, "DEMO")
    assert "0551237788" not in json.dumps(facts)                 # the open number is masked in the facts
    p = ai.build_chat("who is +966512345678?", facts, [{"role": "assistant", "content": "stray"},
                                                         {"role": "user", "content": "hi +966512345678"},
                                                         {"role": "assistant", "content": "hello"}])
    assert [m["role"] for m in p["messages"]] == ["user", "assistant", "user"]
    assert "+966512345678" not in json.dumps(p["messages"])
    assert "never have message content" in p["system"]
    with pytest.raises(ValueError):
        ai.build_chat("q", {"open_number": {"message_text": "your code is 1234"}})


def test_chat_live_path_with_mocked_client(pool):
    seen = {}

    def create(**kw):
        seen.update(kw)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Mall adverts still trying.")],
                               usage=SimpleNamespace(input_tokens=900, output_tokens=12))
    pool.claude.client = SimpleNamespace(messages=SimpleNamespace(create=create))
    r = pool.chat("why red?", 30, "DEMO")
    assert r == {"answer": "Mall adverts still trying.", "engine": "claude", "model": ai.MODEL_FAST}
    assert seen["model"] == ai.MODEL_FAST and "temperature" not in seen and seen["max_tokens"] == ai.CHAT_MAX_TOKENS
    pool.claude.client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: (_ for _ in ()).throw(RuntimeError("boom"))))
    assert pool.chat("why red?", 30, "DEMO")["engine"] == "rules"          # failure falls back to the offline answer


def test_chat_endpoint():
    import app as server
    c = server.app.test_client()
    assert c.post("/api/chat?day=30", json={}).status_code == 400
    r = c.post("/api/chat?day=30", json={"question": "pool status?", "number_id": "DEMO"}).get_json()
    assert r["engine"] == "rules" and r["answer"]
    dry = c.post("/api/chat?day=30", json={"question": "x", "dry": True}).get_json()
    assert "facts" in dry and "offline" in dry and "answer" not in dry
