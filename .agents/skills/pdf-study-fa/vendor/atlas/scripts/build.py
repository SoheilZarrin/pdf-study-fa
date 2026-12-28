#!/usr/bin/env python3
"""Build one self-contained Study Atlas HTML file from a work folder.

Usage: python build.py WORKDIR OUTPUT.html [--skip-validate]

WORKDIR holds course.json and units/NN.json (see references/schema.md).
The HTML needs no server: open it straight from disk. Progress is saved in the
browser's localStorage. Source links are relative, so keep the HTML in the same
folder as the files named in course.json "sources".
"""
import html, json, os, sys
from base64 import b64encode
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "assets")
sys.path.insert(0, HERE)
from validate import validate, load_work, stats  # noqa: E402


FONTS = Path(ASSETS) / "fonts"
ARABIC_RANGES = "U+0600-06FF,U+0750-077F,U+0870-089F,U+08A0-08FF,U+200C-200F,U+FB50-FDFF,U+FE70-FEFF"


def offline_typography():
    styles, notices = [], []
    for family, ranges in (("Vazirmatn", ARABIC_RANGES), ("Inter", "")):
        data = b64encode((FONTS / f"{family}.woff2").read_bytes()).decode("ascii")
        unicode_rule = f"unicode-range:{ranges};" if ranges else ""
        styles.append(
            f"@font-face{{font-family:{family};font-style:normal;font-weight:100 900;"
            f"font-display:swap;{unicode_rule}"
            f"src:url(data:font/woff2;base64,{data}) format('woff2');}}"
        )
        notices.append((FONTS / f"{family}-OFL.txt").read_text(encoding="utf-8-sig"))
    notice = "\n".join(notices).replace("-->", "--&gt;")
    return "\n".join(styles), f"<!-- Bundled font licenses\n{notice}\n-->"

STANDALONE_META = '<meta name="study-packaging" content="standalone-v1">'


def build(work, out, skip_validate=False, *, embedded_pdf=None, teaching_meta=""):
    if not skip_validate:
        html_dir = None if embedded_pdf else os.path.dirname(os.path.abspath(out))
        E, W = validate(work, html_dir)
        for w in W: print("WARN ", w)
        if E:
            for e in E: print("ERROR", e)
            raise SystemExit("Fix the errors above, then build again.")
    course, units = load_work(work)
    units = [u for _, u in sorted(units, key=lambda x: x[1]["n"])]
    for unit in units:
        for unused in ("cards", "mcq", "hl", "num"):
            unit.pop(unused, None)
    data = {**course, "units": units}
    meta = course["meta"]
    js_data = json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    app = "\n".join(open(os.path.join(ASSETS, name), encoding="utf8").read() for name in ("annotate.js", "app.js"))
    css = open(os.path.join(ASSETS, "style.css"), encoding="utf8").read()
    font_css, font_licenses = offline_typography()
    title = meta.get("appTitle") or f"{meta.get('code') or meta['title']} Study Atlas"
    views = "intro guide map sheet coverage".split()
    packaging = STANDALONE_META if embedded_pdf else ""
    page = f"""<!doctype html>
<html lang="{html.escape(meta.get('lang', 'fa'))}" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
{packaging}{teaching_meta}
<title>{html.escape(title)}</title>
{font_licenses}
<style>{font_css}
{css}</style></head><body>
<header class="bar"><div class="brand"><b>{html.escape(title)}</b></div><nav class="tabs" role="tablist" aria-label="بخش‌ها"></nav><button class="iconbtn" id="theme"></button></header>
<main>{''.join(f'<section class="view" id="v-{v}" hidden></section>' for v in views)}</main>
"""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf8") as handle:
        handle.write(page)
        if embedded_pdf:
            handle.write('<script id="embedded-source" type="application/octet-stream">\n')
            with embedded_pdf.open("rb") as source:
                for chunk in iter(lambda: source.read(3 * 32768), b""):
                    handle.write(b64encode(chunk).decode("ascii") + "\n")
            handle.write("</script>\n")
        handle.write(f"<script>const COURSE={js_data};\n{app}</script></body></html>")
    print(f"Built {out} ({os.path.getsize(out)//1024} KB): {stats(work)}")

if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] in ("-h", "--help"): raise SystemExit(__doc__)
    build(sys.argv[1], sys.argv[2], "--skip-validate" in sys.argv)
