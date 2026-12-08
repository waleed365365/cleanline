# CleanLine: technical document

Back to the [README](../README.md). Everything the prototype shows is synthetic or simulated.

## 1. Architecture

```
 operator network (production)            prototype stand-in
 SMS delivery logs, call records    ->    data/mock_events.json
              |
              |  metadata only: number, time, SMS or call, sender ID, sender type
              v
   1 DETECT  ->  2 SCORE  ->  3 NOTIFY  ->  4 RELEASE  ->  number shop
   who is        spam score    senders and    release rules
   trying?       0 to 100      old owner      + human review
```

| Part | File |
|---|---|
| Web server and API (Flask) | `app.py` |
| Synthetic data | `guard/mock_data.py` |
| Known senders, then sender classification | `guard/registry.py`, `guard/classifier.py` |
| Categories, score and release rules | `guard/categories.py`, `guard/scoring.py` |
| Pool state, analytics, notices, simulation | `guard/pool.py` |
| Live stream (Server-Sent Events) | `guard/stream.py` |
| Claude jobs | `guard/ai.py` |
| Business calculator (all inputs are assumptions) | `guard/roi.py` |
| Dashboard and shop (plain HTML, CSS, JavaScript) | `static/` |
| Tests | `tests/` |

## 2. Scope

CleanLine is about **spam and unwanted contact**. Banks, government services, wallets and login codes are outside the
prototype's scope.

## 3. Detect

Each sender ID is placed in a category, in this order:

1. **Registry:** known sender IDs (mock table).
2. **Claude:** unknown senders, judged from the sender ID, type and attempt counts.
3. **Offline rules:** keyword rules, used when Claude is off or unavailable.

## 4. Score

For each sender: `risk = weight × 0.5^(days since last attempt / 14) × min(1, 0.6 + 0.1 × attempts in the last 30 days)`

For the number: `score = 100 × (1 − Π(1 − risk))`

| Category | Weight |
|---|---|
| Debt collection | 0.40 |
| Marketing / spam (SMS and telesales) | 0.35 |
| Delivery / shopping | 0.20 |
| Utilities, clinics, schools | 0.15 |
| Unknown | 0.10 |
| Personal contacts | 0.08 |

A score of 40 or more is red. The weights are judgement calls, not fitted to real data.

## 5. Notify

- **Registered senders, telesales lines and collectors** get a notice that the number was cancelled and will be reassigned.
- **The old owner** gets a list of services to update.
- **Personal contacts** are never contacted.

The prototype writes these notices but does not send them. Sender response is simulated: 2 to 7 days for notified
senders, 5 to 15 days for services the old owner updates, 10 to 25 days for personal contacts. 4% never stop.

## 6. Release

All of these must hold before the shop can sell a number:

| Rule | Value |
|---|---|
| Spam score | below 5 |
| Minimum hold | 30 days, plus 3 days per year of previous use (30 extra days at most) |
| No marketing or debt-collection attempt | for 14 days |
| Human approval | premium numbers only |

**Comparison with today's rule.** The baseline is the three-month hold in CST's National Numbering Plan (RR08, 2024,
clause 2.2.5.2). The prototype marks a number clean as soon as the rules above pass, which can be before day 90. In a
real deployment the operator would still keep the full regulatory hold.

## 7. AI (Claude)

| Job | Model | Input |
|---|---|---|
| Classify unknown senders | `claude-haiku-5-5` | Sender ID, type, counts |
| Explain a number's status | `claude-haiku-5-5` | Score, rules, top senders |
| Write notices (Arabic and English) | `claude-sonnet-5-5` | Last 4 digits, date, sender names |
| Pool insight | `claude-sonnet-5-5` | Totals only |
| Analyst chat | `claude-haiku-5-5` | Totals and the open number's metadata |

- Every job has an offline fallback, so the demo works with no key and no internet.
- The prompt builders refuse any payload that has a message-content field. Tests cover this.
- **Tested live:** the analyst chat, on 7 Dec 2026, through the Cloudflare Worker in `deploy/worker/`. The other four
  jobs were tested only with a mocked client.

## 8. Privacy

- Metadata only: sender, type, count and time. Never message content.
- Private mobile senders are masked on screen and never sent to Claude.
- Only numbers in the hold are checked, before a new customer exists.
- By design, an operator would delete a number's attempt data at release. The prototype does not implement this.

## 9. API

| Endpoint | Purpose |
|---|---|
| `GET /api/pool?day=N` | All numbers with status and score |
| `GET /api/stream` | Live feed of attempts |
| `POST /api/chat` | Analyst chat |
| `POST /api/number-recycling/check` | Mock check in the CAMARA Number Recycling format |

## 10. Limits

- No connection to a real operator. We have not confirmed that every attempt to reach a cancelled number appears in an
  operator's logs.
- How real senders respond to a notice is unknown. A pilot would measure it.
- No load test and no user login. State is kept in memory.

## Sources

- [Lee and Narayanan, Princeton, 2021](https://recyclednumbers.cs.princeton.edu/): in one week, 13 of 200 recycled US numbers received marketing texts.
- [Which?, 2024](https://www.which.co.uk/news/article/phone-number-recycling-investigation-a9rlC8c0RCVu): 7% of those surveyed in the UK had problems, including nuisance calls and texts meant for previous owners.
- [CAMARA Number Recycling](https://camaraproject.org/number-recycling/) and the [FCC Reassigned Numbers Database](https://www.fcc.gov/reassigned-numbers-database).
