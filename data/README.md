# Data

**Synthetic. No real customer data and no message content.** Made by [`guard/mock_data.py`](../guard/mock_data.py) with a
fixed seed (2026), so the same command always gives the same files:

```bash
.venv/bin/python -m guard.mock_data
```

| File | Contents |
|---|---|
| `numbers.csv`, `mock_numbers.json` | 500 cancelled numbers |
| `attempts.csv`, `mock_events.json` | 33,130 SMS and call attempts. The CSV masks private mobile senders |

**Numbers:** `id`, `msisdn`, `cancel_date`, `cancel_day`, `tenure_years`, `premium`, `plan`, `profile`.

**Attempts:** `id`, `number_id`, `ts`, `day`, `type` (SMS or call), `sender`, `sender_type`, `category_truth` (answer key,
used only by tests).

| Profile | Share | Who still contacts the number | Stops without a notice |
|---|---|---|---|
| heavy | 25% | Several advertisers, often telesales, shops, services, a personal contact, sometimes a collector | 70% of senders never stop (collectors never do) |
| updating | 35% | 1 to 3 advertisers, shops, a personal contact, sometimes telesales | After 3 to 70 days |
| light | 20% | Shops, sometimes an advertiser or a personal contact | After 3 to 25 days |
| clean | 10% | Almost nobody | After 3 to 14 days |
| debt | 10% | Debt collectors and an advertiser | Never |

Shares, rates and response times are our assumptions, not measurements.
