"""Checks that every relative link in the Markdown docs points to a file that exists.  python scripts/check_links.py"""
import re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
bad = 0
for md in [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md"), *ROOT.glob("data/*.md"), *ROOT.glob("pitch/*.md"), *ROOT.glob("deploy/*.md")]:
    for target in re.findall(r"\]\(([^)\s]+)\)", md.read_text(encoding="utf-8")):
        if re.match(r"(https?:|mailto:|#)", target):
            continue
        path = (md.parent / target.split("#")[0]).resolve()
        if not path.exists():
            bad += 1
            print(f"BROKEN  {md.relative_to(ROOT)} -> {target}")
print("links ok" if not bad else f"{bad} broken link(s)")
sys.exit(1 if bad else 0)
