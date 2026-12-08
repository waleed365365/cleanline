"""Writes deploy/worker/worker.js from the template, with the chat prompt and model taken from guard/ai.py.

    .venv/bin/python deploy/worker/build_worker.py
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
os.environ["GUARD_USE_CLAUDE"] = "0"
from guard import ai  # noqa: E402

ORIGINS = ["https://number-guard-demo-c1.web.app", "https://number-guard-demo-c1.firebaseapp.com"]
out = (HERE / "worker.template.js").read_text(encoding="utf-8")
for key, value in (("__SYSTEM__", ai._CHAT), ("__MODEL__", ai.CHAT_MODEL), ("__MAX_TOKENS__", ai.CHAT_MAX_TOKENS), ("__ORIGINS__", ORIGINS)):
    out = out.replace(key, json.dumps(value, ensure_ascii=False))
(HERE / "worker.js").write_text(out, encoding="utf-8")
print("wrote deploy/worker/worker.js", len(out), "bytes")
