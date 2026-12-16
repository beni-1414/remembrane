"""Render the ontology figures (ontology_figures.html, next to this file) to PNGs, with Playwright's Chromium.

    python docs/assets/render_figures.py   -> docs/assets/ontology-items.png, docs/assets/ontology-sharing.png

Needs network access for the fonts and Rough.js. The PNGs are drawn at twice their CSS size, so they stay sharp on
GitHub and when shown full width on slides.
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
NAMES = {"f1": "ontology-items.png", "f2": "ontology-sharing.png"}

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1800, "height": 900}, device_scale_factor=2)
    page.goto((HERE / "ontology_figures.html").as_uri(), wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(500)
    for fid, name in NAMES.items():
        page.query_selector(f"#{fid}").screenshot(path=str(HERE / name))
        print("wrote", HERE / name)
    browser.close()
