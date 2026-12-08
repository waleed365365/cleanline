"""Builds the static, serverless copy of the dashboard into deploy/hosted/public/.

    .venv/bin/python deploy/hosted/build.py

The Python backend (app.py, guard/, Flask and the synthetic data) is zipped and runs in the visitor's
browser through Pyodide, so any free static host can serve it (Firebase Hosting, Cloudflare Pages...).
"""
import shutil
import sysconfig
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OUT = HERE / "public"
SITE = Path(sysconfig.get_paths()["purelib"])
PACKAGES = ["flask", "werkzeug", "jinja2", "click", "itsdangerous", "blinker", "markupsafe"]
TAG = '<script src="/browser-backend.js"></script>\n'


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "static", OUT / "static")
    for name in ("index.html", "shop.html"):
        html = (ROOT / "static" / name).read_text(encoding="utf-8")
        assert '<script src="/static/common.js"></script>' in html, name
        (OUT / name).write_text(html.replace('<script src="/static/common.js"></script>', TAG + '<script src="/static/common.js"></script>', 1), encoding="utf-8")
        (OUT / "static" / name).unlink()
    shutil.copy(HERE / "browser-backend.js", OUT / "browser-backend.js")
    (OUT / "py").mkdir()
    with zipfile.ZipFile(OUT / "py" / "app.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(ROOT / "app.py", "app.py")
        for f in sorted((ROOT / "guard").glob("*.py")):
            z.write(f, f"guard/{f.name}")
        for name in ("mock_numbers.json", "mock_events.json"):
            z.write(ROOT / "data" / name, f"data/{name}")
        for pkg in PACKAGES:
            for f in sorted((SITE / pkg).rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts and f.suffix not in (".so", ".pyd", ".pyc"):
                    z.write(f, f"site/{f.relative_to(SITE)}")
            for meta in SITE.glob(f"{pkg}-*.dist-info/METADATA"):      # Flask reads its own version from here
                z.write(meta, f"site/{meta.relative_to(SITE)}")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"built {OUT.relative_to(ROOT)}: {size / 1e6:.1f} MB, app.zip {(OUT / 'py' / 'app.zip').stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
