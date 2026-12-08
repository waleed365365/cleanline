"""Opens the analyst chat in a headless browser and asks two questions.   .venv/bin/python scripts/check_chat.py [base_url] [shot.png]"""
import sys

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5050"
errs = []
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.add_init_script("localStorage.setItem('guardDay','30')")
    pg.goto(BASE + "/", wait_until="domcontentloaded")
    pg.wait_for_selector("#grid .tile", timeout=90000)
    pg.click("#grid .tile >> nth=0")
    pg.wait_for_timeout(1000)
    pg.click("#chatFab")
    pg.wait_for_timeout(600)
    print("context:", pg.inner_text("#chatCtx"), "| chips:", pg.locator("#chatChips button").count())
    pg.click("#chatChips button >> nth=0")
    pg.wait_for_selector(".cbadge", timeout=30000)
    print("engine badge:", pg.inner_text(".cbadge"))
    print("answer:", pg.locator(".cmsg.bot .cbub").last.inner_text()[:220])
    pg.fill("#chatInput", "ما الخطوة التالية؟")
    pg.press("#chatInput", "Enter")
    pg.wait_for_function("document.querySelectorAll('.cbadge').length >= 2", timeout=30000)
    print("badges:", pg.locator(".cbadge").count())
    if len(sys.argv) > 2:
        pg.screenshot(path=sys.argv[2])
    b.close()
print("console errors:", len(errs), errs[:5])
sys.exit(1 if errs else 0)
