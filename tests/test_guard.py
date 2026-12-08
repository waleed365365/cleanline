"""Run:  python -m pytest -q"""
import json
import os
from types import SimpleNamespace

os.environ["GUARD_USE_CLAUDE"] = "0"

from guard import scoring
from guard.classifier import ClaudeClassifier, classify_sender, mask_sender, rules_classify
from guard.mock_data import generate
from guard.pool import Pool


def test_no_message_content_anywhere():
    _, events = generate()
    assert all("text" not in e for e in events)
    assert set(events[0]) == {"id", "number_id", "ts", "day", "type", "sender", "sender_type", "category_truth"}


def test_private_numbers_are_masked():
    assert mask_sender("+966551234567") == "+9665######67"
    assert mask_sender("Promo-Mall") == "Promo-Mall"


def test_registered_sender_uses_registry():
    r = classify_sender("Promo-Mall", "alphanumeric")
    assert r["engine"] == "registry" and r["category"] == "marketing"


def test_rules_on_sender_metadata():
    assert rules_classify("Tahseel-KSA")["category"] == "debt"
    assert rules_classify("+966551112233", "mobile")["category"] == "personal"
    assert rules_classify("+966920001234", "unified", calls=5)["category"] == "debt"


def test_rules_match_mock_answer_key():
    _, events = generate()
    senders = {e["sender"]: e for e in events}
    unreg = [e for e in senders.values() if classify_sender(e["sender"], e["sender_type"])["engine"] != "registry"]
    right = sum(classify_sender(e["sender"], e["sender_type"], 0, 5 if e["type"] == "call" else 0)["category"]
                == e["category_truth"] for e in unreg)
    assert right / len(unreg) > 0.9
    # ...but some business sender IDs match no keyword rule: those are the ones only Claude can place
    assert rules_classify("Khusoomat-KSA")["category"] == "unknown"
    assert rules_classify("تخفيضات-كبرى")["category"] == "unknown"


def _ev(sender, cat, days, stype="alphanumeric"):
    return [{"sender": sender, "category": cat, "day": d, "type": "sms", "sender_type": stype} for d in days]


def test_score_behaviour():
    num = {"id": "T1", "cancel_day": 0}
    spam = _ev("B", "marketing", range(1, 60, 3)) + _ev("C", "debt", range(1, 60, 3))
    assert scoring.score_number(num, spam, 60)["status"] == "red"
    later = scoring.score_number(num, spam, 150)
    assert later["score"] < scoring.GREEN_BELOW and later["releasable"]
    assert scoring.score_number(num, _ev("S", "marketing", range(1, 60)), 60)["score"] > scoring.GREEN_BELOW   # spam alone holds a number


def test_extra_signals_make_release_stricter():
    plain = scoring.thresholds({"tenure_years": 0.5})
    heavy = scoring.thresholds({"tenure_years": 12})
    assert heavy["min_quarantine"] > plain["min_quarantine"]
    assert not plain["needs_review"]
    assert scoring.thresholds({"premium": True})["needs_review"]


def test_review_needs_approval():
    num = {"id": "T3", "cancel_day": 0, "premium": True}
    assert scoring.score_number(num, [], 100)["status"] == "review"
    assert scoring.score_number(num, [], 100, approved=True)["status"] == "green"


def test_notice_stops_the_spam():
    num = {"id": "T4", "cancel_day": 0}
    spam = _ev("Promo-Mall", "marketing", range(1, 150, 2)) + _ev("Offers", "marketing", range(1, 150, 2))
    assert scoring.score_number(num, spam, 120)["status"] == "red"
    after = scoring.score_number(num, spam, 120, notified=30)
    assert after["releasable"] and after["senders"][0]["notice"] == "stopped"


def test_demo_scene_turns_green():
    p = Pool(start_ai=False)
    assert p.assess("DEMO", 20)["status"] == "red"
    p.notify("DEMO", 25)
    assert p.assess("DEMO", 90)["status"] == "green"


def test_auto_notify_clears_the_pool():
    p = Pool(start_ai=False)
    before = p.pool(150)["summary"]
    p.set_auto(True, 20)
    after = p.pool(150)["summary"]
    assert after["red"] < before["red"] / 4 and after["green"] > before["green"]
    # whatever is still held has a sender that ignored the notice: the guard keeps it off the shelf
    for row in p.pool(150)["numbers"]:
        if row["status"] in ("red", "amber"):
            assert any(s["notice"] == "still trying" for s in p.assess(row["id"], 150)["senders"])


def test_shop_only_sells_green():
    p = Pool(start_ai=False)
    p.set_auto(True, 0)
    for n in p.shop(120)["for_sale"]:
        assert p.assess(n["id"], 120)["status"] == "green"


def test_claude_response_parsing():
    c = ClaudeClassifier()
    reply = {"results": [{"key": "k1", "category": "marketing", "confidence": 0.9, "reason": "discount adverts"},
                         {"key": "k2", "category": "nonsense", "confidence": 0.5, "reason": "x"}]}
    sent = {}
    fake = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(reply))])
    c.client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: sent.update(kw) or fake))
    out = c.classify_batch([{"key": "k1", "sender": "Khusoomat-KSA", "sender_type": "alphanumeric", "sms": 4, "calls": 0},
                            {"key": "k2", "sender": "+966551234567", "sender_type": "mobile", "sms": 1, "calls": 0}])
    assert out == {"k1": {"category": "marketing", "confidence": 0.9, "reason": "discount adverts"}}
    assert "551234" not in sent["messages"][0]["content"]          # private digits never leave the operator
