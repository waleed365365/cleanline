# CleanLine

**Every number has a past. We make sure it doesn't follow the next person.**

CleanLine runs inside the mobile operator. Before a cancelled number is sold to a new customer, it checks who is
still sending adverts, telesales calls, debt-collection calls and other messages meant for the *old* owner. It tells
those senders the number was cancelled, and puts the number back on sale only once they stop.

Telethon 2026 · Track: Facilitating Customer Service · Team **customerOne**: Waleed Alsuwayyid, Albatool Abalkhail,
Farah Abalkhail, Shumukh

![Dashboard](docs/screenshots/pool.png)

## بالعربي

**المشكلة:** عندما يُلغى رقم ويُباع لعميل جديد، تستمر الإعلانات واتصالات التسويق والتحصيل الخاصة بصاحبه السابق في الوصول إليه.

**الحل:** أربع خطوات عند المشغّل قبل البيع:

1. **رصد:** من لا يزال يحاول الوصول للرقم الملغى (المرسل والنوع والعدد، دون قراءة محتوى أي رسالة).
2. **تقييم:** درجة إزعاج من 0 إلى 100.
3. **تبليغ:** إبلاغ الجهات المرسلة بإلغاء الرقم، وإبلاغ المالك السابق بما يجب تحديثه.
4. **إفراج:** يُعرض الرقم للبيع فقط بعد توقف الرسائل المزعجة.

## Run it

Needs Python 3.11 or newer (macOS or Linux).

```bash
./run.sh
```

Then open http://localhost:5050. No API key is needed: without one, the app uses its offline rules.

| Page | What it shows |
|---|---|
| `/` | Operator pool: 500 cancelled numbers with their spam score, filters and details |
| `/analysis` | Live feed, charts, AI insight and the business calculator |
| `/shop` | Customer shop: only numbers that are clean |

Press **Demo scene** on the first page to watch one number go from red to green.

**Turn on Claude (optional):** create a `.env` file with `ANTHROPIC_API_KEY=your-key` and restart.

**Run the tests:**

```bash
.venv/bin/python -m pip install -r requirements-dev.txt && .venv/bin/python -m pytest -q
```

## Simulated results

All data is synthetic, so these figures show how the logic behaves. They are not measurements of real Saudi traffic.

| 500 synthetic numbers | Result |
|---|---|
| Still getting the old owner's unwanted messages on day 90, with a fixed hold and no notices | 259 (52%) |
| Clean before day 90 with CleanLine | 464 (93%) |
| Average time until a number is clean with CleanLine | 58.2 days |
| Held past day 90 because a sender kept trying | 34 |

The main assumption is that 96% of senders stop after a notice. A pilot would measure the real figure.

## Documents

| File | Contents |
|---|---|
| [docs/TECHNICAL.md](docs/TECHNICAL.md) | Architecture, data, scoring, AI, privacy, limits |
| [docs/DISCLOSURE.md](docs/DISCLOSURE.md) | Open-source libraries, AI tools and data |
| [data/README.md](data/README.md) | How the synthetic data is made |
| [pitch/CleanLine-Pitch.pdf](pitch/CleanLine-Pitch.pdf) | Pitch deck |
