# Print each lecture page in docs/lectures/ to docs/pdf/<name>.pdf with headless Chromium.
# Runs inside the Playwright image (make lecture-pdf); the figures are drawn by JavaScript,
# so the page is loaded in a real browser, its web fonts awaited, then printed.
import pathlib
import sys

from playwright.sync_api import sync_playwright

SRC = pathlib.Path("docs/lectures")
OUT = pathlib.Path("docs/pdf")
# Print-only page-break rules, added at render time so the HTML stays as written:
# keep each figure and each card whole, and keep headings with what follows.
PRINT_CSS = """@media print {
  .fig, .units > *, tr, .verdict > div { break-inside: avoid; }
  h2, h3, .src { break-after: avoid; }
}"""

pages = sorted(SRC.glob("*.html"))
if not pages:
    sys.exit(f"no HTML pages in {SRC}")
OUT.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch()
    # Default state: light theme, A4-wide viewport, no user interaction.
    context = browser.new_context(color_scheme="light", viewport={"width": 1240, "height": 1754})
    for src in pages:
        page = context.new_page()
        page.goto(src.resolve().as_uri(), wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        page.add_style_tag(content=PRINT_CSS)
        page.emulate_media(media="print", color_scheme="light")
        out = OUT / (src.stem + ".pdf")
        page.pdf(path=str(out), format="A4", print_background=True,
                 margin={"top": "12mm", "bottom": "12mm", "left": "10mm", "right": "10mm"})
        print(f"{src} -> {out}")
        page.close()
    browser.close()
