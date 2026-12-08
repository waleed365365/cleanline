// Analyst chat: a floating button, bottom right. Sends the question with the current day and the open number.
// The server answers from pool metadata only: Claude when a key is set, the offline rules otherwise.
(() => {
  const TX = {
    title: ["Ask the analyst", "اسأل المحلل"],
    sub: ["Answers from pool metadata only. Never message content.", "إجابات من البيانات الوصفية فقط، بدون محتوى الرسائل."],
    ph: ["Ask about the pool or the open number…", "اسأل عن المخزون أو الرقم المفتوح…"],
    send: ["Send", "إرسال"], thinking: ["Thinking…", "جارٍ التحليل…"],
    claude: ["Claude", "Claude"], rules: ["Offline rules", "قواعد محلية"],
    fail: ["Could not get an answer. Try again.", "تعذّر الحصول على إجابة. حاول مرة أخرى."],
    about: ["About number {0}", "عن الرقم {0}"],
    hello: ["Ask me why a number is held, which senders matter, or what to do next.", "اسألني لماذا الرقم محجوز، أو أي الجهات مهمة، أو ما الخطوة التالية."],
    q1: ["Why is this number still held?", "لماذا ما زال هذا الرقم محجوزًا؟"],
    q2: ["Which sender categories matter most right now?", "أي فئات المرسلين أهم الآن؟"],
    q3: ["What should the operator do next?", "ما الخطوة التالية للمشغّل؟"],
    q4: ["How does the 90-day rule compare?", "كيف تقارن قاعدة الـ90 يومًا؟"],
  };
  const tx = (k, ...a) => { let s = TX[k][LANG === "ar" ? 1 : 0]; a.forEach((v, i) => (s = s.replace(`{${i}}`, v))); return s; };
  const history = [];
  let busy = false;

  const fab = document.createElement("button");
  fab.id = "chatFab"; fab.type = "button";
  const ICON = `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M3 4h14v9H9l-4 3v-3H3z" stroke-linejoin="round"/></svg>`;
  const panel = document.createElement("section");
  panel.id = "chatPanel"; panel.hidden = true;
  panel.innerHTML = `<div class="chead"><div><strong id="chatTitle"></strong><div id="chatSub"></div></div><button id="chatClose" class="small" type="button">✕</button></div>
    <div id="chatCtx"></div><div id="chatLog"></div><div id="chatChips"></div>
    <form id="chatForm"><input id="chatInput" maxlength="600" autocomplete="off"><button id="chatSend" type="submit"></button></form>`;
  document.body.append(fab, panel);
  const $c = id => document.getElementById(id);

  function selected() { return typeof S !== "undefined" && S.selected ? S.selected : null; }
  function labels() {
    fab.title = tx("title"); fab.setAttribute("aria-label", tx("title")); fab.innerHTML = ICON + `<span>${tx("title")}</span>`;
    $c("chatTitle").textContent = tx("title"); $c("chatSub").textContent = tx("sub");
    $c("chatInput").placeholder = tx("ph"); $c("chatSend").textContent = tx("send");
    const sel = selected(), d = typeof S !== "undefined" ? S.detail : null;
    $c("chatCtx").textContent = sel && d && d.msisdn ? tx("about", fmtNum(d.msisdn)) : "";
    $c("chatCtx").hidden = !$c("chatCtx").textContent;
    const keys = sel ? ["q1", "q3"] : ["q2", "q3", "q4"];
    $c("chatChips").innerHTML = keys.map(k => `<button type="button" data-q="${k}">${esc(tx(k))}</button>`).join("");
    if (!history.length && !$c("chatLog").children.length) add("bot", tx("hello"));
  }
  function add(who, text, engine) {
    const row = document.createElement("div");
    row.className = "cmsg " + who;
    const bubble = document.createElement("div");
    bubble.className = "cbub"; bubble.textContent = text; bubble.dir = "auto";
    row.append(bubble);
    if (engine) { const b = document.createElement("span"); b.className = "cbadge " + engine; b.textContent = tx(engine === "claude" ? "claude" : "rules"); row.append(b); }
    $c("chatLog").append(row); $c("chatLog").scrollTop = $c("chatLog").scrollHeight;
    return row;
  }
  async function ask(q) {
    q = String(q || "").trim();
    if (!q || busy) return;
    busy = true; $c("chatSend").disabled = true; $c("chatInput").value = "";
    add("me", q);
    const wait = add("bot", tx("thinking"));
    try {
      const day = typeof curDay === "function" ? curDay() : getDay();
      const r = await post(`/api/chat?day=${day}`, {question: q, number_id: selected(), history: history.slice(-6)});
      wait.remove();
      if (!r.answer) throw new Error(r.error || "no answer");
      add("bot", r.answer, r.engine);
      history.push({role: "user", content: q}, {role: "assistant", content: r.answer});
      if (r.engine_info && typeof updateEngine === "function") updateEngine(r.engine_info);
    } catch (e) { wait.remove(); add("bot", tx("fail")); }
    busy = false; $c("chatSend").disabled = false; $c("chatInput").focus();
  }
  function toggle(open) {
    panel.hidden = open === undefined ? !panel.hidden : !open;
    fab.classList.toggle("on", !panel.hidden);
    if (!panel.hidden) { labels(); $c("chatInput").focus(); }
  }
  fab.onclick = () => toggle();
  $c("chatClose").onclick = () => toggle(false);
  $c("chatForm").onsubmit = e => { e.preventDefault(); ask($c("chatInput").value); };
  $c("chatChips").onclick = e => { const b = e.target.closest("[data-q]"); if (b) ask(tx(b.dataset.q)); };
  document.addEventListener("click", e => { if (e.target.closest("#lang, .tile, [data-id], #dclose")) setTimeout(() => { if (!panel.hidden) labels(); }, 400); });
  labels();
})();
