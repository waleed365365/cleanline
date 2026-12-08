// Shared helpers: API, i18n (EN/AR), header, engine badge, category palette, money format.
const api = async (path, opts) => (await fetch(path, opts)).json();
const post = (path, body) => api(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body || {})});
const fmtNum = n => `${n.slice(0, 3)} ${n.slice(3, 6)} ${n.slice(6)}`;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const getDay = () => Number(localStorage.getItem("guardDay") || 0);
const setDay = d => localStorage.setItem("guardDay", d);
let CFG = null;
const loadConfig = async () => (CFG = await api("/api/config"));
const cat = k => (CFG && CFG.categories[k]) || {en: k, ar: k, icon: "?"};
const catLabel = k => (LANG === "ar" ? cat(k).ar : cat(k).en);

// Consistent category palette (charts, chips).
const CAT_COLORS = {
  debt: "#c24b58", commerce: "#d6a335",
  marketing: "#4f86b8", personal: "#B8457F", services: "#8A7D12", unknown: "#7B8794",
};
const catColor = k => CAT_COLORS[k] || "#7B8794";
const catDot = k => `<i class="cdot" style="background:${catColor(k)}" title="${esc(catLabel(k))}"></i>`;

function fmtMoney(v) {
  const a = Math.abs(v);
  if (a >= 1e9) return `SAR ${(v / 1e9).toFixed(1)}bn`;
  if (a >= 1e6) return `SAR ${(v / 1e6).toFixed(1)}m`;
  if (a >= 1e3) return `SAR ${(v / 1e3).toFixed(0)}k`;
  return `SAR ${Math.round(v)}`;
}
const fmtInt = v => Math.round(v).toLocaleString("en-US");

// ---------- i18n ----------
const D = {
  nav_pool: ["Pool", "المخزون"], nav_analysis: ["Analysis", "التحليل"], nav_shop: ["Shop", "المتجر"],
  operator: ["Demo Operator", "مشغّل تجريبي"],
  side_foot: ["Telethon · prototype. Simulated data, not operator data.", "Telethon · نموذج أولي. بيانات محاكاة وليست بيانات مشغّل."],
  demo_tag: ["Demo environment", "بيئة تجريبية · Demo"],
  p_pool: ["Number pool", "مخزون الأرقام"], p_pool_s: ["Cancelled numbers in the hold, scored before resale", "الأرقام الملغاة في فترة الحجز، مقيّمة قبل إعادة البيع"],
  p_analysis: ["Analysis", "التحليل"], p_analysis_s: ["Live attempts, notice effect and the value for the operator", "المحاولات المباشرة وأثر التبليغ والقيمة للمشغّل"],
  p_shop: ["Shop", "المتجر"], p_shop_s: ["Only numbers the guard has released", "الأرقام التي أُفرج عنها فقط"],
  ai_calls: ["AI calls: {0} live · {1} cached", "استدعاءات الذكاء: {0} مباشر · {1} مخزّن"],
  eng_live: ["Claude live · {0}", "Claude مباشر · {0}"], eng_off: ["Offline rules", "قواعد دون اتصال"],
  eng_run: ["(classifying…)", "(جارٍ التصنيف…)"],
  footer: ["Synthetic data · no real customers · metadata only, never message content", "بيانات اصطناعية · لا عملاء حقيقيون · بيانات وصفية فقط، لا محتوى رسائل أبداً"],
  step1: ["1 · Detect · رصد", "١ · رصد"], step2: ["2 · Score · تقييم", "٢ · تقييم"], step3: ["3 · Notify · تبليغ", "٣ · تبليغ"], step4: ["4 · Release · إفراج", "٤ · إفراج"],
  step1d: ["Who still tries to reach each cancelled number: sender ID, type, counts. No message content.", "من لا يزال يحاول الوصول لكل رقم ملغى: المعرّف والنوع والعدد. دون محتوى."],
  step2d: ["Spam score 0–100. Adverts, telesales and debt calls weigh the most.", "درجة الإزعاج 0–100. الإعلانات والتسويق الهاتفي واتصالات التحصيل هي الأثقل."],
  step3d: ["Tell each sender the number is cancelled, and tell the old owner what to update.", "إبلاغ كل جهة بإلغاء الرقم وإبلاغ المالك السابق بما يجب تحديثه."],
  step4d: ["Sell only after the spam stops. Premium numbers need a human sign-off.", "البيع بعد توقف الرسائل المزعجة. الأرقام المميزة تحتاج اعتماداً بشرياً."],
  play: ["Play", "تشغيل"], pause: ["Pause", "إيقاف"], day: ["Day {0} · {1}", "اليوم {0} · {1}"],
  auto_on: ["Auto-notify: on", "تبليغ تلقائي: يعمل"], auto_off: ["Auto-notify: off", "تبليغ تلقائي: متوقف"],
  stream: ["Live stream", "بث مباشر"], speed: ["Speed", "السرعة"], hps: ["{0} h/s", "{0} س/ث"],
  scene: ["Demo scene", "مشهد العرض"], reset: ["Reset", "إعادة ضبط"],
  k_total: ["In quarantine", "في الحجر"], k_red: ["Red", "أحمر"], k_amber: ["Amber", "كهرماني"], k_review: ["Needs reviewer", "بانتظار مراجع"],
  k_green: ["Green: on sale", "أخضر: للبيع"], k_notified: ["Numbers notified", "أرقام تم تبليغها"],
  k_risky: ["Would be resold while still getting the old owner's unwanted messages under today's fixed {0}-day hold", "كانت ستُباع وهي لا تزال تستقبل رسائل مزعجة تخص المالك السابق في ظل الحجز الثابت الحالي ({0} يوماً)"],
  st_red: ["Red", "أحمر"], st_amber: ["Amber", "كهرماني"], st_review: ["Review", "مراجعة"], st_green: ["Green", "أخضر"],
  pill_red: ["RED", "أحمر"], pill_amber: ["AMBER", "كهرماني"], pill_green: ["GREEN · ON SALE", "أخضر · للبيع"], pill_review: ["CLEAN · NEEDS REVIEW", "نظيف · بانتظار مراجع"],
  f_search: ["Search number…", "ابحث عن رقم…"], f_status: ["Status: all", "الحالة: الكل"], f_cat: ["Top category: all", "الفئة الأعلى: الكل"],
  f_profile: ["Profile (synthetic): all", "النمط (اصطناعي): الكل"], f_premium: ["Premium only", "مميز فقط"],
  f_tenure: ["Tenure: any", "مدة الاستخدام: أي"], f_t1: ["< 2 years", "أقل من سنتين"], f_t2: ["2–8 years", "2–8 سنوات"], f_t3: ["> 8 years", "أكثر من 8 سنوات"],
  f_from: ["Cancelled from", "إلغاء من"], f_to: ["to", "إلى"], f_clear: ["Clear filters", "مسح التصفية"],
  n_shown: ["{0} of {1} shown", "{0} من {1} معروض"], filter_chip: ["filter: {0}", "تصفية: {0}"],
  fc_cat: ["category {0}", "الفئة {0}"], fc_score: ["score {0}", "الدرجة {0}"], fc_status: ["status {0}", "الحالة {0}"],
  fc_linked: ["linked senders found", "جهات مرتبطة مرصودة"], fc_notified: ["notified", "تم تبليغها"],
  v_grid: ["Tiles", "بطاقات"], v_table: ["Table", "جدول"],
  legend: ["● notified · ★ premium · ◇ needs reviewer · ▸ demo number", "● تم التبليغ · ★ مميز · ◇ بانتظار مراجع · ◂ رقم العرض"],
  th_num: ["Number", "الرقم"], th_status: ["Status", "الحالة"], th_score: ["Score", "الدرجة"], th_days: ["Days held", "أيام الحجز"],
  th_linked: ["Linked senders", "جهات مرتبطة"], th_att: ["Attempts", "المحاولات"], th_tenure: ["Tenure (y)", "المدة (سنة)"],
  th_plan: ["Plan", "الباقة"], th_cancel: ["Cancelled", "تاريخ الإلغاء"],
  d_cancelled: ["Cancelled {0} · {1} days in quarantine · {2} attempts seen", "أُلغي في {0} · {1} يوماً في الحجر · {2} محاولة مرصودة"],
  d_score: ["Spam score", "درجة الإزعاج"], d_hist: ["Score history", "تطور الدرجة"],
  s_tenure: ["Used {0} years", "استُخدم {0} سنة"],
  s_prem: ["Premium number", "رقم مميز"], s_plan: ["Plan: {0}", "الباقة: {0}"], s_hold: ["Min hold {0} d", "أدنى حجز {0} يوم"],
  s_quiet: ["Quiet {0} d", "هدوء {0} يوم"], s_rev: ["Needs reviewer", "يحتاج مراجعاً"],
  why: ["Why this status · لماذا هذه الحالة", "لماذا هذه الحالة · Why this status"],
  by_claude: ["written by Claude", "كتبه Claude"], by_tpl: ["offline template", "قالب دون اتصال"], writing: ["Claude is writing…", "Claude يكتب…"],
  rel_ok: ["✓ Released. On sale with a clean-number guarantee.", "✓ تم الإفراج. معروض للبيع مع ضمان رقم نظيف."],
  rel_rev: ["All checks passed. A reviewer must approve this premium number.", "اكتملت الفحوص. يجب أن يعتمد مراجع هذا الرقم المميز."],
  approve: ["✓ Approve release", "✓ اعتماد الإفراج"],
  senders: ["Who is still trying to reach the old owner", "من لا يزال يحاول الوصول للمالك السابق"],
  th_sender: ["Sender", "الجهة"], th_sms: ["SMS / calls", "رسائل / مكالمات"], th_last: ["Last", "آخر"], th_risk: ["Risk", "الخطر"], th_notice: ["After notice", "بعد التبليغ"], th_eng: ["Engine", "المحرك"],
  stopped: ["stopped ✓", "توقفت ✓"], trying: ["still trying", "ما زالت تحاول"],
  timeline_h: ["Attempts per sender (dots) and notice day (line)", "المحاولات لكل جهة (نقاط) ويوم التبليغ (خط)"],
  notices_h: ["Step 3 · Notices", "الخطوة ٣ · التبليغات"], no_notice: ["No linked services: nothing to notify.", "لا خدمات مرتبطة: لا شيء للتبليغ."],
  sent_day: ["Sent on day {0}.", "أُرسل في اليوم {0}."], to_senders: ["To each registered sender ({0})", "إلى كل جهة مسجلة ({0})"],
  to_owner: ["To the old owner", "إلى المالك السابق"], to_owner_ar: ["إلى صاحب الرقم السابق", "إلى صاحب الرقم السابق"],
  send_notices: ["Send notices", "إرسال التبليغات"], regen: ["↻ Rewrite with AI", "↻ إعادة الكتابة بالذكاء"],
  attempts_h: ["Latest attempts (metadata only, no content)", "آخر المحاولات (بيانات وصفية فقط، دون محتوى)"],
  nothing: ["Nothing yet.", "لا شيء بعد."],
  try_h: ["Try a sender · جرّب جهة مرسلة", "جرّب جهة مرسلة"],
  try_note: ["The guard never reads messages. It judges an unknown sender from its ID, its type and how often it tries.", "الحارس لا يقرأ الرسائل. يحكم على الجهة المجهولة من معرّفها ونوعها وتكرار محاولاتها."],
  classify: ["Classify", "صنّف"], examples: ["Examples:", "أمثلة:"],
  // analysis
  feed_h: ["Live feed", "البث المباشر"], feed_hint: ["Turn on Live stream", "فعّل البث المباشر"], feed_recv: ["{0} received", "{0} واردة"],
  classifying_c: ["Claude classifying…", "Claude يصنّف…"], classifying: ["Classifying…", "جارٍ التصنيف…"],
  ak_total: ["In quarantine", "في الحجر"], ak_today: ["Attempts today", "محاولات اليوم"], ak_sens: ["Spam today (marketing + debt calls)", "مزعجة اليوم (تسويق + تحصيل)"],
  ak_notified: ["Numbers notified", "أرقام تم تبليغها"], ak_notices: ["Notices to senders", "تبليغات للجهات"], ak_stopped: ["Senders stopped after notice", "جهات توقفت بعد التبليغ"],
  ak_clean: ["Released clean", "أُفرج عنها نظيفة"], ak_avg: ["Avg days to clean release (vs 90 fixed)", "متوسط أيام الإفراج النظيف (مقابل 90 ثابتة)"],
  ak_head: ["would have been sold while still getting unwanted messages under the fixed {0}-day rule (simulated)", "كانت ستُباع وهي تستقبل رسائل مزعجة في ظل قاعدة الـ {0} يوماً الثابتة (محاكاة)"],
  c_time: ["Attempts over time by category", "المحاولات عبر الزمن حسب الفئة"], c_score: ["Score distribution", "توزيع الدرجات"],
  c_funnel: ["Detect → Score → Notify → Release", "رصد ← تقييم ← تبليغ ← إفراج"], c_cat: ["Sender categories", "فئات الجهات"],
  c_notice: ["Notice effect", "أثر التبليغ"], c_days: ["Days to clean release", "أيام الإفراج النظيف"],
  fn_detect: ["Detect", "رصد"], fn_score: ["Score", "تقييم"], fn_notify: ["Notify", "تبليغ"], fn_release: ["Release", "إفراج"],
  attempts: ["Attempts", "المحاولات"], unique_s: ["unique senders", "جهات فريدة"], numbers: ["numbers", "أرقام"],
  nb_before: ["14 days before notice", "14 يوماً قبل التبليغ"], nb_after: ["days 8–21 after", "الأيام 8–21 بعده"],
  nb_cap: ["Attempts fell {0}% after notice (simulated sender response)", "انخفضت المحاولات {0}% بعد التبليغ (استجابة جهات مُحاكاة)"],
  nb_none: ["No notices sent yet: turn on Auto-notify", "لم تُرسل تبليغات بعد: فعّل التبليغ التلقائي"],
  hist_cap: ["{0} clean before day 90 · {1} held longer · {2} never clean in the 200-day window · {3} need a reviewer", "{0} نظيفة قبل اليوم 90 · {1} محجوزة أطول · {2} لم تصبح نظيفة خلال 200 يوم · {3} تحتاج مراجعاً"],
  fixed90: ["fixed 90-day rule", "قاعدة الـ 90 الثابتة"], numbers_ax: ["Numbers", "أرقام"],
  insight_h: ["AI insight", "تحليل بالذكاء الاصطناعي"], insight_btn: ["AI insight", "تحليل ذكي"], insight_note: ["Sends aggregate counts only.", "يرسل أعداداً مجمّعة فقط."],
  insight_f: ["Findings", "الملاحظات"], insight_a: ["Recommended action", "الإجراء المقترح"], insight_off: ["Offline rules", "قواعد دون اتصال"],
  roi_h: ["ROI panel", "لوحة العائد"], roi_note: ["Every input is an assumption, not a published Saudi figure.", "كل مُدخل هو افتراض وليس رقماً سعودياً منشوراً."],
  case_low: ["Low", "منخفض"], case_mid: ["Mid", "متوسط"], case_high: ["High", "مرتفع"], assumption: ["assumption", "افتراض"],
  r_rel: ["Numbers released a year (millions)", "أرقام تُعاد سنوياً (ملايين)"], r_prob: ["% causing a support case", "% تسبب بلاغ دعم"],
  r_cost: ["Cost per case (SAR)", "تكلفة البلاغ (ر.س)"], r_cost_src: ["Computed from contacts, swap and churn; moving it overrides that sum", "محسوبة من الاتصالات والاستبدال والفقد؛ تحريكها يتجاوز هذا المجموع"],
  r_pnum: ["Price per screened number (SAR)", "سعر الرقم المفحوص (ر.س)"], r_prev: ["% of cases prevented", "% من البلاغات المُمنعة"],
  r_all: ["All assumptions", "كل الافتراضات"],
  o_cases: ["Support cases a year", "بلاغات الدعم سنوياً"], o_cost: ["Yearly cost of the problem", "التكلفة السنوية للمشكلة"], o_saves: ["Operator saves", "يوفّر المشغّل"],
  o_pays: ["Operator pays", "يدفع المشغّل"], o_ret: ["Operator return ×", "عائد المشغّل ×"], o_api: ["Number-check API revenue", "إيراد واجهة فحص الأرقام"], o_rev: ["Our revenue in KSA", "إيرادنا في المملكة"],
  o_cpc: ["Cost per case", "تكلفة البلاغ"], o_tbl: ["Fixed cases", "الحالات الثابتة"],
  // shop
  shop_h: ["Choose your new number · اختر رقمك الجديد", "اختر رقمك الجديد"], shop_sub: ["Customer view: only numbers the guard has cleared are on sale", "واجهة العميل: لا يُعرض إلا ما أجازه الحارس"],
  hero1: ["Every number comes with a clean-number guarantee ✓", "كل رقم مضمون نظيف ✓"],
  hero2: ["No adverts, telesales or debt calls meant for the previous owner. If you get one, we replace the number for free.", "لا إعلانات ولا تسويق هاتفي ولا اتصالات تحصيل تخص المالك السابق. إن وصلتك واحدة نستبدل الرقم مجاناً."],
  on_sale: ["{0} numbers on sale · {1} held back until the spam stops", "{0} رقماً للبيع · {1} محجوزة حتى يتوقف الإزعاج"],
  guar: ["✓ Clean-number guarantee · spam score {0} · monitored {1} days", "✓ ضمان رقم نظيف · درجة الإزعاج {0} · مراقب {1} يوماً"],
  choose: ["Choose this number", "اختر هذا الرقم"], reserved: ["Reserved ✓", "تم الحجز ✓"], more: ["Show more", "عرض المزيد"],
  none_clean: ["No numbers are clean yet. Move the day slider forward.", "لا أرقام نظيفة بعد. حرّك شريط الأيام للأمام."],
  scene_shop: ["Now in the shop ✓", "أصبح الآن في المتجر ✓"], open_shop: ["Open the shop →", "افتح المتجر ←"],
};
let LANG = localStorage.getItem("guardLang") || "en";
function t(k, ...a) {
  const e = D[k]; let s = e ? e[LANG === "ar" ? 1 : 0] : k;
  a.forEach((v, i) => (s = s.split(`{${i}}`).join(v)));
  return s;
}
function applyI18n(root) {
  (root || document).querySelectorAll("[data-i18n]").forEach(e => {
    const args = e.dataset.args ? e.dataset.args.split("|") : [];
    e.textContent = t(e.dataset.i18n, ...args);
  });
  (root || document).querySelectorAll("[data-i18n-ph]").forEach(e => (e.placeholder = t(e.dataset.i18nPh)));
  const html = document.documentElement;
  html.lang = LANG; html.dir = LANG === "ar" ? "rtl" : "ltr";
  const b = document.getElementById("lang"); if (b) b.textContent = LANG === "ar" ? "EN" : "عربي";
}
function toggleLang() {
  LANG = LANG === "ar" ? "en" : "ar";
  localStorage.setItem("guardLang", LANG);
  applyI18n(document);
  if (typeof onLang === "function") onLang();
  if (ENGINE) updateEngine(ENGINE);
}

// ---------- header + engine ----------
let ENGINE = null;
function renderHeader(active) {
  document.getElementById("hdr").innerHTML = `
    <a class="brand" href="/"><span class="bn">Clean<b>Line</b></span></a>
    <div class="side-sub">NUMBER LIFECYCLE INTELLIGENCE</div>
    <span class="title"><small data-i18n="operator"></small></span>
    <nav>
      <a href="/" data-tab="pool" data-i18n="nav_pool" class="${active === "pool" ? "active" : ""}"></a>
      <a href="/analysis" data-tab="analysis" data-i18n="nav_analysis" class="${active === "analysis" ? "active" : ""}"></a>
      <a href="/shop" data-i18n="nav_shop" class="${active === "shop" ? "active" : ""}"></a>
    </nav>
    <div class="hright"><span id="engine" class="badge rules">…</span><span id="aiCalls" class="badge"></span>
      <button id="lang" class="small" title="العربية / English"></button>
      <div class="side-foot" data-i18n="side_foot"></div></div>`;
  document.getElementById("lang").onclick = toggleLang;
  applyI18n(document);
}
function updateEngine(e) {
  if (!e) return;
  ENGINE = e;
  const el = document.getElementById("engine"); if (!el) return;
  if (e.live) {
    el.className = "badge claude";
    el.textContent = t("eng_live", e.model_fast) + (e.status === "running" ? " " + t("eng_run") : "");
  } else {
    el.className = "badge rules";
    el.textContent = t("eng_off") + (e.status === "running" ? " " + t("eng_run") : "");
  }
  el.title = e.status || "";
  const c = e.calls || {live: 0, cached: 0};
  document.getElementById("aiCalls").textContent = t("ai_calls", c.live, c.cached);
}
const refreshEngine = async () => { try { updateEngine(await api("/api/ai/status")); } catch (e) {} };
