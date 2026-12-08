"""Live stream: replays the synthetic delivery attempts in simulated time, as Server-Sent Events.

Each connection has its own clock: it starts at `from_day` and advances `speed` simulated hours per
real second. Attempts are emitted when the clock passes their timestamp, unless the sender was
notified and has stopped. A sender ID the registry does not know is first emitted as "pending"
("Claude classifying..."), then resolved a moment later by Claude (or the cache, or the offline rules).

Messages:  tick {day, hour, ts}   attempt {...metadata...}   classified {sender, category, engine}   end {}
"""
import bisect
import json
import time
from datetime import timedelta

from .mock_data import DEMO_DAYS, EPOCH

TICK_S = 0.5            # real seconds between ticks
MAX_PER_TICK = 25       # keep the feed readable at high speeds
RESOLVE_AFTER_S = 1.5   # how long a new unknown sender shows as "classifying"


def sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def stream(pool, from_day=0, speed=1.0, sleep=time.sleep, clock=time.time, max_ticks=None):
    """Generator of SSE strings. `sleep`, `clock` and `max_ticks` are injectable for tests."""
    events = pool.raw_events                      # already sorted by timestamp
    stamps = [e["ts"] for e in events]
    now = EPOCH + timedelta(days=from_day)
    end = EPOCH + timedelta(days=DEMO_DAYS + 1)
    i = bisect.bisect_left(stamps, now.isoformat(timespec="seconds"))
    seen, pending, ticks = set(), [], 0
    yield sse("tick", {"day": from_day, "hour": 0, "ts": now.isoformat(timespec="seconds")})
    while now < end and (max_ticks is None or ticks < max_ticks):
        sleep(TICK_S)
        ticks += 1
        now += timedelta(hours=speed * TICK_S)
        limit, sent = now.isoformat(timespec="seconds"), 0
        while i < len(events) and stamps[i] <= limit:
            e = events[i]
            i += 1
            label = pool.labels[e["sender"]]
            if not pool.event_visible(e, label):
                continue
            item = pool.feed_item(e)
            if pool.is_unknown_sender(e["sender"]) and e["sender"] not in seen:
                seen.add(e["sender"])
                item["pending"] = True
                pending.append((clock() + RESOLVE_AFTER_S, e["sender"]))
            if sent < MAX_PER_TICK or item.get("pending"):
                sent += 1
                yield sse("attempt", item)
        due = [s for t, s in pending if t <= clock()]
        if due:
            pending = [(t, s) for t, s in pending if t > clock()]
            for sender, result in pool.resolve_live(due).items():
                yield sse("classified", {"sender": sender, **result})
        day = (now - EPOCH).days
        yield sse("tick", {"day": min(day, DEMO_DAYS), "hour": now.hour, "ts": limit})
    yield sse("end", {})
