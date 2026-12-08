"""Works out WHO is still trying to reach the old owner of a cancelled number, from METADATA ONLY.

Telecom confidentiality rules protect message content, so the guard never reads it.
It only sees, per sender: the sender ID, the sender type (registered name, mobile, landline,
9200 call centre), and how many SMS and call attempts it made.

Three engines, tried in this order for each sender:
  1. registry : the sender ID is a registered organisation (most marketing and shopping traffic)
  2. claude   : unknown sender -> Claude judges the sender ID and its attempt pattern
  3. rules    : offline keyword rules on the sender ID, used when Claude is off,
                has no credentials, fails, or has not finished yet

Claude results are cached in data/ai_cache.json (see guard/ai.py) so the demo never pays twice for the same
sender and still works with no internet.
"""
import re

from .ai import MODEL_FAST as MODEL, ClaudeAI, cache_key, friendly_error
from .mock_data import mask_sender
from .registry import lookup

ClaudeClassifier = ClaudeAI      # the classifier is job 1 of guard/ai.py


# ---------------------------------------------------------------- 3. offline rules
NAME_RULES = [  # (category, pattern on the sender ID) checked top to bottom
    ("debt",       r"collect|tahseel|tahsil|recover|تحصيل"),
    ("marketing",  r"promo|offer|sale|deals|عروض"),
    ("services",   r"school|madrasa|clinic|hosp|health|shifa|sehha|electric|water|مدرس|عيادة|مستشفى"),
    ("commerce",   r"shop|store|zone|laundry|books|delivery|express|mart|market|gym|fit"),
]
_COMPILED = [(c, re.compile(p, re.IGNORECASE)) for c, p in NAME_RULES]


def rules_classify(sender, sender_type="alphanumeric", sms=0, calls=0):
    for cat, rx in _COMPILED:
        if rx.search(sender):
            return {"category": cat, "confidence": 0.6, "reason": f"sender name looks like {cat}"}
    if sender_type == "mobile":
        return {"category": "personal", "confidence": 0.5, "reason": "private mobile number"}
    if sender_type in ("unified", "landline") and calls >= 3:
        return {"category": "debt", "confidence": 0.4, "reason": "company line calling repeatedly"}
    return {"category": "unknown", "confidence": 0.2, "reason": "no rule matched"}


def try_live(claude, sender, sender_type, sms=3, calls=0):
    """For the dashboard's 'try a sender' box: run every engine on one sender ID."""
    hit = lookup(sender)
    out = {"sender": mask_sender(sender), "sender_type": sender_type,
           "registry": {"category": hit[0], "name": hit[1]} if hit else None,
           "rules": rules_classify(sender, sender_type, sms, calls), "claude": None, "claude_error": None}
    if claude and claude.client is not None:
        try:
            k = cache_key(sender)
            out["claude"] = claude.classify_batch([{"key": k, "sender": sender, "sender_type": sender_type,
                                                    "sms": sms, "calls": calls}]).get(k)
        except Exception as exc:
            out["claude_error"] = str(exc)
    else:
        out["claude_error"] = f"Claude is {claude.status if claude else 'off'}"
    return out


# ---------------------------------------------------------------- 1 + 2 + 3 together
def classify_sender(sender, sender_type, sms=0, calls=0, claude=None):
    """Classify one sender from metadata. Returns what the dashboard shows."""
    hit = lookup(sender)
    if hit:
        return {"category": hit[0], "engine": "registry", "confidence": 1.0,
                "reason": "registered sender ID", "sender_name": hit[1]}
    if claude:
        cached = claude.get(sender)
        if cached:
            return {**cached, "engine": "claude", "sender_name": mask_sender(sender)}
    return {**rules_classify(sender, sender_type, sms, calls), "engine": "rules", "sender_name": mask_sender(sender)}
