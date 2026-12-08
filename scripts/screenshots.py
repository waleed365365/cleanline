"""Opens every view in a headless browser, runs the demo scene end to end, saves screenshots to
docs/screenshots/ and fails on any browser console error.

    ./run.sh   (in another terminal)      .venv/bin/python scripts/screenshots.py [http://127.0.0.1:5050]
"""
import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5050"
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
errors = []


def post(path):
    urllib.request.urlopen(urllib.request.Request(BASE + path, data=b"{}", method="POST",
                                                  headers={"Content-Type": "application/json"})).read()


def watch(page, name):
    page.on("console", lambda m: errors.append(f"{name}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"{name}: {e}"))


with sync_playwright() as p:
    b = p.chromium.launch()
    post("/api/reset")

    # 1. Pool tab, day 30, then the detail drawer of the demo number
    page = b.new_page(viewport={"width": 1440, "height": 900})
    watch(page, "pool")
    page.add_init_script("localStorage.setItem('guardDay', '30')")
    page.goto(BASE + "/", wait_until="networkidle")
    page.wait_for_selector("#grid .tile")
    assert page.locator("#grid .tile").count() == 500, "expected 500 tiles"
    page.screenshot(path=str(OUT / "pool.png"))
    page.click("#grid .tile >> nth=0")
    page.wait_for_selector("#drawer.open, #drawer:visible")
    page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / "drawer.png"))
    page.keyboard.press("Escape")
    page.click("#vTbl")
    page.wait_for_timeout(400)
    page.screenshot(path=str(OUT / "pool-table.png"))

    # 2. Analysis tab with auto-notify on, live stream, AI insight
    page.goto(BASE + "/analysis", wait_until="networkidle")
    page.click("#auto")
    page.evaluate("document.getElementById('day').value = 60; document.getElementById('day').dispatchEvent(new Event('input'))")
    page.wait_for_timeout(1200)
    page.click("#stream")
    page.wait_for_timeout(7000)
    feed_rows = page.locator("#feed > *").count()
    assert feed_rows > 5, f"live feed did not fill ({feed_rows} rows)"
    page.click("#stream")
    page.click("#insightBtn")
    page.wait_for_timeout(1500)
    sizes = page.evaluate("[...document.querySelectorAll('#tab-analysis canvas')].map(c => [c.clientWidth, c.clientHeight])")
    assert len(sizes) == 6 and all(w > 100 and h > 100 for w, h in sizes), f"charts not rendered: {sizes}"
    page.screenshot(path=str(OUT / "analysis.png"))
    page.locator("#roi").scroll_into_view_if_needed()
    page.screenshot(path=str(OUT / "roi.png"))
    page.close()

    # 3. Arabic
    page = b.new_page(viewport={"width": 1440, "height": 900})
    watch(page, "arabic")
    page.add_init_script("localStorage.setItem('guardDay', '60')")
    page.goto(BASE + "/", wait_until="networkidle")
    page.locator("#hdr button", has_text="AR").or_(page.locator("#hdr button", has_text="ع")).first.click()
    page.wait_for_timeout(800)
    assert page.evaluate("document.documentElement.dir") == "rtl"
    page.screenshot(path=str(OUT / "pool-arabic.png"))
    page.evaluate("localStorage.clear()")
    page.close()

    # 4. Demo scene end to end (about a minute)
    post("/api/reset")
    page = b.new_page(viewport={"width": 1440, "height": 900})
    watch(page, "demo")
    page.goto(BASE + "/", wait_until="networkidle")
    page.click("#scene")
    seen, shots = [], {"2 ·": "demo-1-red.png", "3 ·": "demo-2-notified.png", "stopped": "demo-3-spam-stops.png",
                       "4 ·": "demo-scene.png"}
    for _ in range(600):
        text = page.inner_text("#sceneBar") if page.is_visible("#sceneBar") else ""
        for key, name in list(shots.items()):
            if key in text:
                page.wait_for_timeout(700)
                page.screenshot(path=str(OUT / name))
                seen.append(key)
                del shots[key]
        if page.locator("#sceneBar a[href='/shop']").count():
            break
        page.wait_for_timeout(250)
    assert not shots, f"demo scene never showed: {list(shots)} (saw {seen})"
    status = json.load(urllib.request.urlopen(BASE + "/api/number/DEMO?day=200"))["status"]
    assert status == "green", f"demo number ended {status}"
    page.close()

    # 5. Shop, right after the scene: the demo number must be on sale
    page = b.new_page(viewport={"width": 1440, "height": 900})
    watch(page, "shop")
    page.goto(BASE + "/shop", wait_until="networkidle")
    page.wait_for_timeout(800)
    page.screenshot(path=str(OUT / "shop.png"))
    page.close()

    # 6. No internet: block the CDNs, the charts must still draw from the local Chart.js copy
    ctx = b.new_context(viewport={"width": 1440, "height": 900})
    ctx.route("**/*", lambda r: r.abort() if "127.0.0.1" not in r.request.url and "localhost" not in r.request.url else r.continue_())
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(f"offline: {e}"))
    page.goto(BASE + "/analysis", wait_until="domcontentloaded")
    page.wait_for_timeout(3000)
    assert page.evaluate("typeof Chart") != "undefined", "Chart.js local fallback did not load"
    assert page.locator("#tab-analysis canvas").count() == 6
    page.screenshot(path=str(OUT / "analysis-offline.png"))
    ctx.close()
    b.close()

post("/api/reset")
print("screenshots:", ", ".join(sorted(f.name for f in OUT.glob("*.png"))))
print("console errors:", len(errors))
for e in errors[:20]:
    print("  ", e)
sys.exit(1 if errors else 0)
