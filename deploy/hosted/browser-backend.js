// Hosted build: runs the real Python backend (Flask app + rule engine) inside the browser with Pyodide,
// so the dashboard works on any free static host. No server, no API key, synthetic data only.
// Each visitor gets their own private copy of the pool; a page reload resets it.
(() => {
  const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/";
  const CHAT_URL = "https://number-guard-chat.hos-80834b.workers.dev";   // Cloudflare Worker that holds the Claude key
  const realFetch = window.fetch.bind(window);
  const BOOT = `
import os, sys, json
os.environ["GUARD_USE_CLAUDE"] = "0"
os.chdir("/home/pyodide/app")
sys.path[:0] = ["/home/pyodide/app", "/home/pyodide/app/site"]
import app as A
from guard.stream import stream
_client = A.app.test_client()
_streams = {}
def call(method, url, body):
    r = _client.open(url, method=method, data=body or None, content_type="application/json" if body else None)
    return json.dumps([r.status_code, r.get_data(as_text=True)])
def stream_open(sid, day, speed):
    _streams[sid] = stream(A.pool, max(0, int(float(day))), max(0.25, min(48.0, float(speed))), sleep=lambda s: None)
def stream_pull(sid):
    g, out = _streams.get(sid), []
    if g is None:
        return "[]"
    for chunk in g:
        out.append(chunk)
        if chunk.startswith("event: tick") or chunk.startswith("event: end"):
            break
    else:
        _streams.pop(sid, None)
    return json.dumps(out)
def stream_close(sid):
    _streams.pop(sid, None)
`;
  let overlay, keyReady = null;
  const say = msg => {
    if (!overlay) {
      overlay = document.createElement("div");
      overlay.style.cssText = "position:fixed;inset:0;z-index:99999;background:#f4f7f6;color:#142c26;display:flex;flex-direction:column;gap:14px;align-items:center;justify-content:center;font:600 18px system-ui,Tahoma,sans-serif;text-align:center;padding:24px";
      (document.body || document.documentElement).appendChild(overlay);
    }
    overlay.innerHTML = `<div style="font-size:28px;color:#087b59">CleanLine</div><div>${msg}</div><div style="font-weight:400;font-size:13px;color:#61736d">Hosted demo: the engine runs in your browser on synthetic data. First load takes a few seconds.</div>`;
  };
  const script = src => new Promise((ok, bad) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = () => bad(new Error("could not load " + src)); document.head.appendChild(s); });
  const paint = () => new Promise(r => requestAnimationFrame(() => setTimeout(r, 30)));

  const ready = (async () => {
    if (document.readyState === "loading") await new Promise(r => document.addEventListener("DOMContentLoaded", r, { once: true }));
    say("Loading the engine…");
    await script(PYODIDE + "pyodide.js");
    const py = await loadPyodide({ indexURL: PYODIDE });
    say("Loading 500 numbers and 48,135 delivery attempts…");
    const zip = await (await realFetch("/py/app.zip")).arrayBuffer();
    py.unpackArchive(zip, "zip", { extractDir: "/home/pyodide/app" });
    await paint();
    await py.runPythonAsync(BOOT);
    overlay.remove();
    return py;
  })().catch(e => { say("Could not start the demo: " + e.message); throw e; });

  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    const u = new URL(url, location.href);
    if (u.origin !== location.origin || !u.pathname.startsWith("/api/")) return realFetch(input, init);
    const py = await ready;
    const method = ((init && init.method) || "GET").toUpperCase();
    const body = init && typeof init.body === "string" ? init.body : "";
    const call = (b) => JSON.parse(py.globals.get("call")(method, u.pathname + u.search, b));
    const reply = (status, text) => new Response(text, { status, headers: { "Content-Type": "application/json" } });
    if (u.pathname === "/api/chat" && method === "POST" && CHAT_URL) {
      // Facts and the offline answer come from the in-browser engine; Claude is asked through the Worker.
      let req = {};
      try { req = JSON.parse(body || "{}"); } catch (e) { /* handled by the engine below */ }
      const [st, txt] = call(JSON.stringify({ ...req, dry: true }));
      if (st !== 200) return reply(st, txt);
      const dry = JSON.parse(txt);
      try {
        keyReady = keyReady || realFetch(CHAT_URL).then(r => r.json()).then(j => Boolean(j.key_set)).catch(() => false);
        if (!(await keyReady)) throw new Error("no key on the chat proxy yet");
        const r = await realFetch(CHAT_URL, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question: req.question, facts: dry.facts, history: req.history || [] }) });
        if (r.ok) { const j = await r.json(); if (j.answer) return reply(200, JSON.stringify({ answer: j.answer, engine: "claude", model: j.model })); }
      } catch (e) { /* no key, offline or rate-limited: fall through to the offline answer */ }
      return reply(200, JSON.stringify({ answer: dry.offline, engine: "rules" }));
    }
    const [status, text] = call(body);
    return reply(status, text);
  };

  // Stand-in for the server's Server-Sent Events feed: pulls one tick of events from Python every 0.5 s.
  let nextId = 1;
  class LocalEventSource {
    constructor(url) {
      this.id = nextId++; this.listeners = {}; this.readyState = 0;
      const u = new URL(url, location.href);
      ready.then(py => {
        if (this.readyState === 2) return;
        this.py = py; this.readyState = 1;
        py.globals.get("stream_open")(this.id, u.searchParams.get("day") || "0", u.searchParams.get("speed") || "1");
        this.pull();
        this.timer = setInterval(() => this.pull(), 500);
      });
    }
    pull() {
      for (const chunk of JSON.parse(this.py.globals.get("stream_pull")(this.id))) {
        const ev = /^event: (.*)$/m.exec(chunk), data = /^data: (.*)$/m.exec(chunk);
        const type = ev ? ev[1] : "message";
        (this.listeners[type] || []).forEach(fn => fn({ type, data: data ? data[1] : "" }));
        if (type === "end") this.close();
      }
    }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    close() { this.readyState = 2; clearInterval(this.timer); if (this.py) this.py.globals.get("stream_close")(this.id); }
  }
  window.EventSource = LocalEventSource;
})();
