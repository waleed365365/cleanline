"""Checks the hosted (in-browser) build end to end.   .venv/bin/python scripts/check_hosted.py [base_url] [shot_dir]"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
SHOTS = Path(sys.argv[2]) if len(sys.argv) > 2 else None
errors = []

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1440, "height": 900})
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    t0 = time.time()
    page.goto(BASE + "/", wait_until="domcontentloaded")
    cfg = page.evaluate("fetch('/api/config').then(r => r.json())")
    print(f"engine ready in {time.time() - t0:.1f}s; pool_size={cfg['pool_size']}")
    t0 = time.time()
    pool = page.evaluate("fetch('/api/pool?day=30').then(r => r.json())")
    print(f"/api/pool: {len(pool['numbers'])} numbers in {time.time() - t0:.2f}s; summary={pool['summary']}")
    sim = page.evaluate("fetch('/api/simulation').then(r => r.json())")
    print("simulation keys:", sorted(sim)[:6])
    r = page.evaluate("fetch('/api/number/DEMO/notify', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'}).then(r => r.status)")
    print("POST notify status:", r)
    page.evaluate("fetch('/api/reset', {method:'POST'})")
    page.wait_for_timeout(1500)
    if SHOTS: page.screenshot(path=str(SHOTS / "hosted-pool.png"))
    page.goto(BASE + "/analysis", wait_until="domcontentloaded")
    page.wait_for_selector("#stream", timeout=90000)
    page.evaluate("fetch('/api/config').then(r => r.json())")
    page.click("#stream")
    page.wait_for_timeout(6000)
    rows = page.locator("#feed .frow").count()
    print("live feed rows after 6s:", rows)
    if SHOTS: page.screenshot(path=str(SHOTS / "hosted-analysis.png"))
    page.goto(BASE + "/shop", wait_until="domcontentloaded")
    page.evaluate("fetch('/api/config').then(r => r.json())")
    page.wait_for_timeout(1500)
    if SHOTS: page.screenshot(path=str(SHOTS / "hosted-shop.png"))
    b.close()

print("console errors:", len(errors))
for e in errors[:10]:
    print("  ", e[:300])
sys.exit(1 if errors or rows == 0 else 0)
