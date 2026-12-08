"""Claude's back-end jobs. Claude is a classifier, writer and analyst here, never a customer-facing chatbot.
A fifth job, `chat`, answers operator staff's questions about the pool from the same metadata (see build_chat).

  job        model (default)      what it gets (metadata only)            what it returns
  classify   claude-haiku-5-5     unknown sender IDs + attempt counts     category, confidence, reason
  explain    claude-haiku-5-5     one number's score breakdown            2-line Arabic + English explanation
  notices    claude-sonnet-5-5    number tail, cancel date, sender names  notices to senders and old owner
  insight    claude-sonnet-5-5    pool aggregates only                    3 findings + 1 recommended action

Rules enforced in code:
  - build_prompt() is the ONLY place a prompt is built. It refuses any payload that carries a
    message-content field and masks private mobile numbers.
  - Every reply is JSON constrained by a schema (output_config.format).
  - Every call is logged (job, model, tokens, latency) to data/ai_log.jsonl and cached in
    data/ai_cache.json, so a repeated question costs nothing and works with no internet.
  - If Claude is off, has no credentials, times out or declines, the caller falls back to the
    offline engine (rules and templates). The demo never depends on the network.

Sampling note: claude-haiku-5-5 and claude-sonnet-5-5 reject a non-default `temperature`, so none is
sent. Determinism comes from the schema, low effort and the cache.
"""
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

from .categories import CATEGORIES, CATEGORY_KEYS
from .mock_data import mask_sender

ROOT = Path(__file__).resolve().parent.parent
CACHE_FILE = ROOT / "data" / "ai_cache.json"
LOG_FILE = ROOT / "data" / "ai_log.jsonl"
BATCH = 40
TIMEOUT_S = 45.0
MAX_RETRIES = 2

# A payload key with one of these names would mean message content is leaving the operator.
FORBIDDEN_KEYS = {"content", "body", "text", "message", "message_text", "sms_text", "payload"}
_PRIVATE = re.compile(r"\+9665\d{8}")


def load_env():
    """Read KEY=VALUE lines from guard/.env (never committed) without overriding the environment."""
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()
MODEL_FAST = os.environ.get("GUARD_MODEL_FAST") or os.environ.get("GUARD_MODEL") or "claude-haiku-5-5"
MODEL_WRITER = os.environ.get("GUARD_MODEL_WRITER", "claude-sonnet-5-5")

_CONTEXT = """You work inside a Saudi mobile operator's "CleanLine" number guard. When a line is cancelled, the operator holds
the number and later resells it. The problem is SPAM: adverts, telesales, debt-collection calls and
other messages meant for the PREVIOUS owner keep coming, and the new owner would receive them.
Banks, government services, wallets and login codes are out of scope: do not bring them up. The guard runs before the sale: Detect, Score, Notify, Release.

You only ever get metadata (sender ID, sender type, SMS or call, attempt counts, days). You never see message
content, because telecom confidentiality protects it. Private mobile digits are hidden."""

_CLASSIFY = _CONTEXT + """

Task: classify who each sender is. Categories:
- debt: debt collection agencies, repeated calls from company lines about overdue balances
- services: utilities, hospitals, clinics, schools, housing
- commerce: deliveries, shops, gyms, memberships, ride-hailing
- personal: private individuals (friends, family)
- marketing: promotions, bulk ads, telesales, prize messages
- unknown: cannot tell, or a bank, government service, wallet or login-code sender (out of scope)

Sender IDs may be English, Arabic, or transliterated Arabic (Tahseel = collection, Khusoomat and
Takhfeedat = discounts, Madrasa = school). Return the same `key` you were given, a confidence from 0 to 1 and a short
English reason (under 12 words)."""

_EXPLAIN = _CONTEXT + """

Task: explain one number's status to the operator's reviewer. You get its score (0-100 spam score: unwanted
traffic meant for the old owner), its status (red, amber, review, green), the reasons the release gate gave, and the senders still
trying. Write exactly two short lines in Arabic and the same two lines in English:
line 1 says why the number has this status, naming the senders that matter;
line 2 says what must happen before it can be released (or that it is released).
Use only the facts given. Plain language, no markdown."""

_NOTICES = _CONTEXT + """

Task: write the step-3 notices for one cancelled number.
1. sender_notice_en and sender_notice_ar: one formal notice the operator sends to each linked organisation.
   It says the number ending in the given digits was cancelled by its subscriber on the given date and will be
   reassigned, and asks them to remove it from their customer record and stop sending adverts, messages or
   collection calls to it. No personal data beyond the number ending and the date. Under 60 words each.
2. owner_ar then owner_en: a short friendly message to the previous owner on their current contact. It lists
   the services still trying to reach the old number (use the names given), asks them to update their mobile
   number with each, and says the operator has told the registered senders and will not resell the number
   until the attempts stop. Arabic first and natural (Saudi formal-friendly). Under 70 words each.
Use only the facts given. No markdown."""

_INSIGHT = _CONTEXT + """

Task: you are the pool analyst. You get aggregate counts for the quarantine pool (by status, by sender
category, trends, the effect of notices, the top unknown senders). Return exactly 3 short findings an
operations manager can act on, each with the figure it rests on, and 1 recommended action. Use only the
numbers given; do not invent figures. Each item has an English and an Arabic version. One sentence each."""


_CHAT = _CONTEXT + """

Task: you are the pool analyst an operations employee can ask questions. Every question comes with a JSON
block of facts: pool counts by status, attempts by sender category, the effect of notices, the top unknown
senders, the policy simulation and, when the employee has a number open, that number's score, release-gate
reasons and senders.

Rules:
- Answer only from the facts given. If the facts do not hold the answer, say so in one sentence and say what
  the dashboard can show instead. Never invent a figure, a sender or a date.
- Figures under policy_simulation come from a simulation on synthetic data: call them simulated.
- You never have message content and must not guess it.
- If the question is not about the number pool, recycled numbers or this dashboard, say briefly that you only
  answer questions about the pool.
- Reply in the language of the question (Arabic or English). Plain text, no markdown, at most 110 words.
  Lead with the answer, then the one or two figures it rests on, then the next step if there is one."""
CHAT_MODEL = MODEL_FAST
CHAT_MAX_TOKENS = 2500        # the model may think before it answers; 600 left some answers empty
CHAT_MAX_QUESTION = 600
CHAT_HISTORY_TURNS = 6


def build_chat(question, facts, history=None):
    """Prompt for the analyst chat. Same rule as build_prompt: metadata only, private digits masked."""
    assert_metadata_only(facts)
    question = str(question or "").strip()[:CHAT_MAX_QUESTION]
    turns = []
    for h in (history or [])[-CHAT_HISTORY_TURNS:]:
        if isinstance(h, dict) and h.get("role") in ("user", "assistant") and str(h.get("content", "")).strip():
            turns.append({"role": h["role"], "content": _PRIVATE.sub(lambda m: mask_sender(m.group(0)), str(h["content"])[:1200])})
    while turns and turns[0]["role"] != "user":          # the API needs the first turn to be the user's
        turns.pop(0)
    turns = [t for i, t in enumerate(turns) if i == 0 or t["role"] != turns[i - 1]["role"]]
    if turns and turns[-1]["role"] == "user":
        turns.pop()
    user = ("Facts (JSON):\n" + json.dumps(_mask(facts), ensure_ascii=False, sort_keys=True)
            + "\n\nQuestion: " + _PRIVATE.sub(lambda m: mask_sender(m.group(0)), question))
    return {"job": "chat", "model": CHAT_MODEL, "system": _CHAT, "max_tokens": CHAT_MAX_TOKENS,
            "messages": turns + [{"role": "user", "content": user}]}


def _obj(props, required=None):
    return {"type": "object", "properties": props, "required": required or list(props),
            "additionalProperties": False}


_S = {"type": "string"}
JOBS = {
    "classify": {"model": MODEL_FAST, "system": _CLASSIFY, "effort": "low", "max_tokens": 8000,
                 "schema": _obj({"results": {"type": "array", "items": _obj({
                     "key": _S, "category": {"type": "string", "enum": CATEGORY_KEYS},
                     "confidence": {"type": "number"}, "reason": _S})}})},
    "explain": {"model": MODEL_FAST, "system": _EXPLAIN, "effort": "low", "max_tokens": 2000,
                "schema": _obj({"ar": _S, "en": _S})},
    "notices": {"model": MODEL_WRITER, "system": _NOTICES, "effort": "low", "max_tokens": 4000,
                "schema": _obj({"sender_notice_en": _S, "sender_notice_ar": _S, "owner_ar": _S, "owner_en": _S})},
    "insight": {"model": MODEL_WRITER, "system": _INSIGHT, "effort": "medium", "max_tokens": 4000,
                "schema": _obj({"findings": {"type": "array", "items": _obj({"en": _S, "ar": _S})},
                                "action": _obj({"en": _S, "ar": _S})})},
}


class AIUnavailable(Exception):
    """Claude is off or failed: the caller should use the offline engine."""


def assert_metadata_only(value, path="payload"):
    """Raise if anything that looks like message content is about to be sent."""
    if isinstance(value, dict):
        for k, v in value.items():
            if str(k).lower() in FORBIDDEN_KEYS:
                raise ValueError(f"message content must never be sent to the model: {path}.{k}")
            assert_metadata_only(v, f"{path}.{k}")
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            assert_metadata_only(v, f"{path}[{i}]")


def _mask(value):
    if isinstance(value, dict):
        return {k: _mask(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_mask(v) for v in value]
    if isinstance(value, str):
        return _PRIVATE.sub(lambda m: mask_sender(m.group(0)), value)
    return value


def build_prompt(job, payload):
    """The single place every prompt is built. Metadata only, private digits masked."""
    assert_metadata_only(payload)
    spec = JOBS[job]
    return {"job": job, "model": spec["model"], "system": spec["system"], "schema": spec["schema"],
            "effort": spec["effort"], "max_tokens": spec["max_tokens"],
            "user": json.dumps(_mask(payload), ensure_ascii=False, sort_keys=True)}


def cache_key(sender):
    return hashlib.sha1(mask_sender(sender).encode("utf-8")).hexdigest()[:16]


def friendly_error(exc):
    name = type(exc).__name__
    if name in ("AuthenticationError", "PermissionDeniedError") or "api_key" in str(exc).lower() \
            or "auth" in str(exc).lower():
        return "off (no Claude credentials: put ANTHROPIC_API_KEY in guard/.env)"
    if name in ("APIConnectionError", "APITimeoutError"):
        return "off (no internet connection to the Claude API)"
    return f"error: {name}: {str(exc)[:120]}"


class ClaudeAI:
    def __init__(self):
        self.cache = {}
        if CACHE_FILE.exists():
            try:
                self.cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            except ValueError:
                self.cache = {}
        self._lock = threading.Lock()
        self.calls = {"live": 0, "cached": 0, "failed": 0, "input_tokens": 0, "output_tokens": 0}
        self.by_job = {}
        self.last = None
        self.status = "off"          # off... | ready | running | done | error: ...
        self.client = None
        if os.environ.get("GUARD_USE_CLAUDE", "1") == "0":
            self.status = "off (GUARD_USE_CLAUDE=0)"
            return
        if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or (Path.home() / ".config" / "anthropic").exists()):
            self.status = "off (no Claude credentials: put ANTHROPIC_API_KEY in guard/.env)"
            return
        try:
            import anthropic
            self.client = anthropic.Anthropic(timeout=TIMEOUT_S, max_retries=MAX_RETRIES)
            self.status = "ready"
        except Exception as exc:                  # SDK missing or no credentials
            self.status = f"off ({type(exc).__name__})"

    # ------------------------------------------------------------------ state
    @property
    def live(self):
        return self.client is not None

    def info(self):
        return {"live": self.live, "status": self.status, "model_fast": MODEL_FAST, "model_writer": MODEL_WRITER,
                "calls": dict(self.calls), "by_job": dict(self.by_job), "cached_entries": len(self.cache),
                "last": self.last}

    def _save_cache(self):
        CACHE_FILE.parent.mkdir(exist_ok=True)
        CACHE_FILE.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")

    def _log(self, job, model, ok, cached, latency_ms, usage=None, error=None):
        tin = int(getattr(usage, "input_tokens", 0) or 0)
        tout = int(getattr(usage, "output_tokens", 0) or 0)
        rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "job": job, "model": model, "ok": ok, "cached": cached,
               "latency_ms": latency_ms, "input_tokens": tin, "output_tokens": tout}
        if error:
            rec["error"] = error
        with self._lock:
            self.calls["cached" if cached else "live" if ok else "failed"] += 1
            self.calls["input_tokens"] += tin
            self.calls["output_tokens"] += tout
            self.by_job[job] = self.by_job.get(job, 0) + 1
            self.last = rec
            try:
                LOG_FILE.parent.mkdir(exist_ok=True)
                with open(LOG_FILE, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except OSError:
                pass

    # ------------------------------------------------------------------ one call
    def call(self, job, payload, use_cache=True):
        """Run one job. Returns the parsed JSON. Raises AIUnavailable if Claude cannot answer."""
        p = build_prompt(job, payload)
        key = f"{job}:" + hashlib.sha1((p["model"] + "|" + p["user"]).encode("utf-8")).hexdigest()[:20]
        if use_cache and key in self.cache:
            self._log(job, p["model"], True, True, 0)
            return self.cache[key]
        if self.client is None:
            raise AIUnavailable(self.status)
        start = time.time()
        try:
            response = self.client.messages.create(
                model=p["model"],
                max_tokens=p["max_tokens"],
                system=p["system"],
                output_config={"effort": p["effort"], "format": {"type": "json_schema", "schema": p["schema"]}},
                messages=[{"role": "user", "content": p["user"]}],
            )
            if response.stop_reason in ("refusal", "max_tokens"):
                raise RuntimeError(f"model stopped: {response.stop_reason}")
            data = json.loads(next(b.text for b in response.content if b.type == "text"))
        except Exception as exc:
            err = friendly_error(exc)
            self._log(job, p["model"], False, False, int(1000 * (time.time() - start)), error=err)
            if err.startswith("off"):
                self.client, self.status = None, err      # stop trying: the offline engine takes over
            raise AIUnavailable(err) from exc
        self._log(job, p["model"], True, False, int(1000 * (time.time() - start)), getattr(response, "usage", None))
        if use_cache:
            with self._lock:
                self.cache[key] = data
                self._save_cache()
        return data

    # ------------------------------------------------------------------ job 5: analyst chat
    def chat(self, question, facts, history=None):
        """Free-text answer to an operator's question about the pool. Raises AIUnavailable when Claude is off."""
        p = build_chat(question, facts, history)
        if self.client is None:
            raise AIUnavailable(self.status)
        start = time.time()
        try:
            response = self.client.messages.create(model=p["model"], max_tokens=p["max_tokens"],
                                                   system=p["system"], messages=p["messages"])
            if response.stop_reason == "refusal":
                raise RuntimeError("model stopped: refusal")
            answer = "".join(b.text for b in response.content if b.type == "text").strip()
            if not answer:
                raise RuntimeError("empty answer")
        except Exception as exc:
            err = friendly_error(exc)
            self._log("chat", p["model"], False, False, int(1000 * (time.time() - start)), error=err)
            if err.startswith("off"):
                self.client, self.status = None, err
            raise AIUnavailable(err) from exc
        self._log("chat", p["model"], True, False, int(1000 * (time.time() - start)), getattr(response, "usage", None))
        return answer

    # ------------------------------------------------------------------ job 1: classify senders
    def get(self, sender):
        return self.cache.get(cache_key(sender))

    def classify_batch(self, items):
        """items: list of {"key", "sender", "sender_type", "sms", "calls"}. Returns {key: result}."""
        payload = [{"key": i["key"], "sender": mask_sender(i["sender"]), "sender_type": i["sender_type"],
                    "sms_attempts": i["sms"], "call_attempts": i["calls"]} for i in items]
        data = self.call("classify", payload, use_cache=False)
        out = {}
        for r in data["results"]:
            if r["category"] in CATEGORIES:
                out[r["key"]] = {"category": r["category"], "confidence": round(float(r["confidence"]), 2),
                                 "reason": r["reason"][:120]}
        return out

    def classify_all(self, items, on_progress=None):
        """Classify every item not in the cache, BATCH at a time, saving the cache as it goes."""
        todo = [i for i in items if i["key"] not in self.cache]
        if not todo:
            self.status = "done" if self.live else self.status
            return
        self.status = "running"
        try:
            for start in range(0, len(todo), BATCH):
                result = self.classify_batch(todo[start:start + BATCH])
                with self._lock:
                    self.cache.update(result)
                    self._save_cache()
                if on_progress:
                    on_progress()
            self.status = "done"
        except AIUnavailable as exc:
            self.status = str(exc)
