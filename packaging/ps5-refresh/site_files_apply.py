"""Add the Files link to the site home page and check the files page exists."""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]

def text(rel):
    return (ROOT / rel).read_text(encoding="utf-8")

def put(rel, value):
    (ROOT / rel).write_text(value, encoding="utf-8")

page = text("docs/index.html")
if 'href="files.html"' not in page:
    old = '        <a href="#downloads">Downloads</a>\n'
    if old not in page:
        raise SystemExit("Downloads navigation anchor missing")
    page = page.replace(old, old + '        <a href="files.html">Files</a>\n')

note = 'Open the files page ↗'
if note not in page:
    old_p = '<p>One file for each app. Your system is marked “For your device”. You can still pick any other system below.</p>'
    if old_p not in page:
        raise SystemExit("Downloads intro anchor missing")
    page = page.replace(
        old_p,
        '<p>One file for each app. Your system is marked “For your device”. You can still pick any other system below. <a href="files.html" style="color:#005cb8;font-weight:800;">Open the files page ↗</a></p>',
        1,
    )
put("docs/index.html", page)

files = ROOT / "docs" / "files.html"
if not files.is_file():
    raise SystemExit("docs/files.html is missing")
if "file-search" not in files.read_text(encoding="utf-8"):
    raise SystemExit("docs/files.html is incomplete")
print("SITE_FILES_APPLIED")
