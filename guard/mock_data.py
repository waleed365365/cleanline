"""Generates a SYNTHETIC pool of cancelled Saudi numbers and the delivery attempts still reaching them.

Run:  python -m guard.mock_data
      writes data/mock_numbers.json, data/mock_events.json (loaded by the app)
      and data/numbers.csv, data/attempts.csv (for people to open)

METADATA ONLY: each attempt is (time, sms or call, sender ID, sender type). There is no message
text anywhere, because telecom confidentiality rules protect the content of messages.

Everything here is invented. Brand names appear only as sender IDs so the demo looks
realistic; no real customer data is involved. Same seed = same data.

Arrival model: every sender is its own Poisson process. Its rate depends on the category
(RATE_PER_WEEK), fades slowly as the old owner's contacts age (DECAY per day), and ends when that
sender gives up on its own (stop_after). The sharp drop after a notice is applied later, at
scoring time (scoring.stop_lag), because it depends on when the operator sends the notice.
"""
import csv
import json
import math
import random
from datetime import datetime, timedelta
from pathlib import Path

from .registry import lookup

SEED = 2026
BASE_DAYS = 150          # the first data set stopped here; days up to 150 are generated exactly as before
DEMO_DAYS = 200          # the dashboard slider runs from day 0 to day 200, so every number passes day 90 of its hold
POOL_SIZE = 499          # + 1 scripted demo number = 500 cancelled numbers in quarantine
DEMO_NUMBER_ID = "DEMO"
EPOCH = datetime(2026, 7, 1)   # day 0 of the simulation
DECAY = 0.996

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

RATE_PER_WEEK = {"marketing": 1.5, "debt": 2.5, "services": 0.5, "commerce": 0.8, "personal": 0.6, "unknown": 0.3}

SERVICES = ["SEC", "NWC"]
COMMERCE = ["Jahez", "HungerStation", "noon", "Amazon", "SMSA", "Careem"]
MARKETING = ["Promo-Mall", "Offers", "MegaSale", "Travel-Deals", "Perfume-Promo"]
TELESALES = ["+966112346001", "+966112346002"]
AGENCIES = ["+966112345001", "+966112345002"]

# Senders that are NOT in the registry: the AI has to judge them from the sender ID alone.
# Some match the offline keyword rules; the ones marked "hard" do not, so only Claude can place them.
UNREGISTERED = {
    "debt":       ["Collect-Co", "Tahseel-KSA", "Tahseel-Riyadh", "تحصيل-الديون", "KSA-Recovery",
                   "Mutalaba-Co",                                      # hard
                   "+966920001234", "+966920004471", "+966920007350", "+966920009902"],
    "marketing":  ["Best-Deals", "Aqar-Offers", "PromoWorld", "عروض-اليوم",
                   "Khusoomat-KSA", "Takhfeedat", "Win-Big", "تخفيضات-كبرى"],   # hard
    "services":   ["School-Msg", "Clinic-Shifa", "DarAlShifa-Hosp", "MadrasaAlNoor", "مستشفى-الحياة",
                   "Tower-Mgmt"],                                      # hard
    "commerce":   ["FitZone", "Nokhba-Laundry", "JarirBooks", "Dukkan-Online", "توصيل-سريع"],  # last two: hard
    "personal":   ["+9665{n8}"],
    "unknown":    ["INFO", "Notify", "MSG-1020"],
}

PROFILES = [("heavy", 0.25), ("updating", 0.35), ("light", 0.20), ("clean", 0.10), ("debt", 0.10)]

EVENT_FIELDS = ["id", "number_id", "ts", "day", "type", "sender", "sender_type", "category_truth"]
NUMBER_FIELDS = ["id", "msisdn", "cancel_date", "cancel_day", "tenure_years", "premium",
                 "plan", "profile"]


def sender_type(sender):
    if sender.startswith("+9665"):
        return "mobile"
    if sender.startswith("+9669200"):
        return "unified"            # 9200 numbers are company call centres
    if sender.startswith("+966"):
        return "landline"
    return "alphanumeric"


def mask_sender(sender):
    """Private phone numbers are shown as +9665######12 (keep the last two digits)."""
    if sender.startswith("+9665") and len(sender) > 6:
        return sender[:5] + "#" * (len(sender) - 7) + sender[-2:]
    return sender


def day_to_date(day):
    return (EPOCH + timedelta(days=day)).date().isoformat()


def _fill(rng, s):
    return s.format(n8=rng.randint(10000000, 99999999))


def _poisson(rng, lam):
    """Number of arrivals in one day for a Poisson process with mean `lam` (Knuth)."""
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def _time_of_day(rng, kind, cat):
    """Seconds after midnight. Calls and collectors keep business hours; codes arrive at any time."""
    if kind == "call" or cat in ("debt", "marketing", "services"):
        hour = rng.triangular(9, 21, 14)
    else:
        hour = rng.triangular(0, 24, 15)
    return int(hour * 3600) % 86400


def _pick_senders(rng, profile):
    """Return a list of (sender_id, truth_category, stop_after_days)."""
    out = []
    never = 10_000

    def reg(sid, stop):
        out.append((sid, lookup(sid)[0], stop))

    def unreg(cat, stop):
        out.append((_fill(rng, rng.choice(UNREGISTERED[cat])), cat, stop))

    if profile == "heavy":            # on many marketing lists that never clean up by themselves
        stop = lambda: never if rng.random() < 0.7 else rng.randint(30, 150)
        for m in rng.sample(MARKETING, rng.randint(2, 3)): reg(m, stop())
        if rng.random() < 0.6: unreg("marketing", stop())
        if rng.random() < 0.5: reg(rng.choice(TELESALES), stop())
        for c in rng.sample(COMMERCE, 2): reg(c, stop())
        reg(rng.choice(SERVICES), stop())
        unreg("personal", stop())
        if rng.random() < 0.4: unreg("services", stop())
        if rng.random() < 0.3: reg(rng.choice(AGENCIES), never)
    elif profile == "updating":       # the old owner moves their accounts and the lists fade
        stop = lambda: rng.randint(3, 70)
        for m in rng.sample(MARKETING, rng.randint(1, 2)): reg(m, stop())
        if rng.random() < 0.3: unreg("marketing", stop())
        if rng.random() < 0.2: reg(rng.choice(TELESALES), stop())
        for c in rng.sample(COMMERCE, rng.randint(1, 2)): reg(c, stop())
        if rng.random() < 0.5: unreg("commerce", stop())
        unreg("personal", stop())
    elif profile == "light":
        stop = lambda: rng.randint(3, 25)
        if rng.random() < 0.5: reg(rng.choice(MARKETING), stop())
        for c in rng.sample(COMMERCE, rng.randint(1, 2)): reg(c, stop())
        if rng.random() < 0.5: unreg("personal", stop())
        if rng.random() < 0.3: unreg("unknown", stop())
    elif profile == "clean":          # almost nothing left
        if rng.random() < 0.5: unreg("personal", rng.randint(3, 14))
    elif profile == "debt":
        reg(rng.choice(AGENCIES), never)
        unreg("debt", never)
        if rng.random() < 0.5: unreg("debt", never)
        reg(rng.choice(MARKETING), never)
    return out


def _msisdn(rng, used, premium=False):
    while True:
        if premium:   # "golden" numbers with repeated digits
            d = str(rng.randint(1, 9))
            n = "05" + rng.choice("0345689") + rng.choice([d * 7, "000" + d * 4, d * 3 + "0000"])
        else:
            n = "05" + rng.choice("0345689") + "".join(str(rng.randint(0, 9)) for _ in range(7))
        if n not in used:
            used.add(n)
            return n


def _event(num, day, secs, kind, sender, cat):
    ts = EPOCH + timedelta(days=day, seconds=secs)
    return {"id": None, "number_id": num["id"], "ts": ts.isoformat(timespec="seconds"), "day": day, "type": kind,
            "sender": sender, "sender_type": sender_type(sender),
            "category_truth": cat}                      # answer key, only used by tests


def _events_for(rng, num, senders):
    events, base_rng = [], rng
    for sender, cat, stop_after in senders:
        rng = base_rng
        rate = RATE_PER_WEEK[cat] / 7
        for day in range(num["cancel_day"] + 1, DEMO_DAYS + 1):
            k = day - num["cancel_day"]
            if k > stop_after:
                break
            if day == BASE_DAYS + 1:        # days after 150 use their own generator, so days 0-150 never change
                rng = random.Random(f"{SEED}-{num['id']}-{sender}-ext")
            for _ in range(_poisson(rng, rate * (DECAY ** k))):   # the old owner's contacts slowly fade
                kind = "call" if cat in ("debt", "marketing") and sender_type(sender) != "alphanumeric" else "sms"
                if cat == "personal" and rng.random() < 0.5:
                    kind = "call"
                events.append(_event(num, day, _time_of_day(rng, kind, cat), kind, sender, cat))
    return events


def generate(seed=SEED, size=POOL_SIZE):
    rng = random.Random(seed)
    names, weights = zip(*PROFILES)
    numbers, events, used = [], [], set()

    # the scripted demo scene: a red number that keeps getting adverts, telesales calls and a collector's calls
    demo = {"id": DEMO_NUMBER_ID, "msisdn": "0551237788", "cancel_day": -10, "profile": "heavy",
            "tenure_years": 7.5, "premium": False, "plan": "postpaid", "demo": True}
    numbers.append(demo)
    used.add(demo["msisdn"])
    drng = random.Random(seed + 1)
    demo_senders = [("Offers", "marketing", 10_000), ("+966112346001", "marketing", 10_000),
                    ("+966112345001", "debt", 10_000), ("Jahez", "commerce", 10_000), ("noon", "commerce", 10_000)]
    events += _events_for(drng, demo, demo_senders)
    xrng = random.Random(seed + 2)
    for day in range(demo["cancel_day"] + 2, DEMO_DAYS + 1, 3):    # the mall's adverts arrive every 3 days
        events.append(_event(demo, day, _time_of_day(drng if day <= BASE_DAYS else xrng, "sms", "marketing"), "sms",
                             "Promo-Mall", "marketing"))

    for i in range(size):
        profile = rng.choices(names, weights)[0]
        premium = rng.random() < 0.08
        num = {"id": f"N{i + 1:03d}", "msisdn": _msisdn(rng, used, premium),
               "cancel_day": rng.randint(-100, -5),        # cancelled up to 100 days before the demo starts
               "profile": profile,                          # generator's answer key; the guard never reads it
               "tenure_years": round(rng.choice([0.4, 1, 2, 3.5, 5, 8, 12, 15]) * rng.uniform(0.8, 1.2), 1),
               "premium": premium,
               "plan": "postpaid" if rng.random() < (0.45 if profile in ("heavy", "debt") else 0.2) else "prepaid"}
        numbers.append(num)
        events += _events_for(rng, num, _pick_senders(rng, profile))

    for n in numbers:
        n["cancel_date"] = day_to_date(n["cancel_day"])
    events.sort(key=lambda e: (e["ts"], e["number_id"], e["sender"]))
    for i, e in enumerate(events, 1):
        e["id"] = f"E{i:06d}"
    return numbers, events


def write(seed=SEED, size=POOL_SIZE):
    numbers, events = generate(seed, size)
    DATA_DIR.mkdir(exist_ok=True)
    (DATA_DIR / "mock_numbers.json").write_text(json.dumps(numbers, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA_DIR / "mock_events.json").write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
    with open(DATA_DIR / "numbers.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, NUMBER_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(numbers)
    with open(DATA_DIR / "attempts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, EVENT_FIELDS)
        w.writeheader()
        w.writerows({**e, "sender": mask_sender(e["sender"])} for e in events)   # private mobiles masked
    return numbers, events


if __name__ == "__main__":
    n, e = write()
    print(f"wrote {len(n)} numbers and {len(e)} attempts to {DATA_DIR}")
