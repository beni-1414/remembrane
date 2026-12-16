"""The README header: a vault door with a health cross, and the word "Remembrane" as outlines.

    uv run python docs/assets/make_logo.py [path/to/UbuntuSans[wdth,wght].ttf]

Writes logo-light.svg and logo-dark.svg next to this file. The letters are converted to paths, because GitHub shows
SVGs as images and an image can't load fonts. Font: Ubuntu Sans (Ubuntu Font Licence), Medium weight.
"""

import math
import sys
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

HERE = Path(__file__).parent
FONT = Path(sys.argv[1] if len(sys.argv) > 1 else "/usr/share/fonts/truetype/ubuntu/UbuntuSans[wdth,wght].ttf")
WORD, SIZE, WEIGHT, TRACKING = "Remembrane", 62, 500, -0.6     # tracking in px between letters

THEMES = {   # ink for the word, accent for the mark
    "light": {"ink": "#1b1f24", "accent": "#257de0"},
    "dark": {"ink": "#e6edf3", "accent": "#4c9cf0"},
}


def word_path() -> tuple[str, float, float]:
    """The word as one SVG path at baseline y=0, with its width and cap height."""
    font = instantiateVariableFont(TTFont(FONT), {"wght": WEIGHT, "wdth": 100})
    gs, cmap = font.getGlyphSet(), font.getBestCmap()
    upm = font["head"].unitsPerEm
    scale = SIZE / upm
    x, parts = 0.0, []
    for ch in WORD:
        name = cmap[ord(ch)]
        pen = SVGPathPen(gs)
        gs[name].draw(TransformPen(pen, (scale, 0, 0, -scale, x, 0)))
        parts.append(pen.getCommands())
        x += gs[name].width * scale + TRACKING
    cap = font["OS/2"].sCapHeight * scale
    return " ".join(parts), x - TRACKING, cap


def mark(accent: str) -> str:
    """A vault door, 96 x 96: a rounded square with two hinges, a round inner door with four bolts, and a health
    cross in its centre."""
    bolts = ""
    for a in (45, 135, 225, 315):
        r = math.radians(a)
        x1, y1, x2, y2 = 48 + 32 * math.cos(r), 48 + 32 * math.sin(r), 48 + 38 * math.cos(r), 48 + 38 * math.sin(r)
        bolts += f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>'
    return f'''<g fill="none" stroke="{accent}" stroke-width="5" stroke-linecap="round">
    <rect x="6.5" y="6.5" width="83" height="83" rx="20"/>
    <circle cx="48" cy="48" r="27"/>
    {bolts}
  </g>
  <g fill="{accent}">
    <rect x="1" y="26" width="6" height="12" rx="2"/>
    <rect x="1" y="58" width="6" height="12" rx="2"/>
    <path d="M43 33.5h10a1.5 1.5 0 0 1 1.5 1.5v8.5h8.5a1.5 1.5 0 0 1 1.5 1.5v10a1.5 1.5 0 0 1-1.5 1.5h-8.5v8.5a1.5 1.5 0 0 1-1.5 1.5h-10a1.5 1.5 0 0 1-1.5-1.5v-8.5h-8.5a1.5 1.5 0 0 1-1.5-1.5v-10a1.5 1.5 0 0 1 1.5-1.5h8.5v-8.5a1.5 1.5 0 0 1 1.5-1.5z"/>
  </g>'''


def build(theme: str) -> str:
    d, width, cap = word_path()
    gap, mark_size = 26, 96
    word_x = mark_size + gap
    baseline = 48 + cap / 2          # the word's capitals centred on the mark
    w, h = word_x + width + 4, mark_size
    c = THEMES[theme]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.1f} {h}" width="{w:.0f}" height="{h}" '
            f'role="img" aria-label="Remembrane">\n  <title>Remembrane</title>\n  {mark(c["accent"])}\n'
            f'  <path fill="{c["ink"]}" transform="translate({word_x} {baseline:.2f})" d="{d}"/>\n</svg>\n')


if __name__ == "__main__":
    for theme in THEMES:
        (HERE / f"logo-{theme}.svg").write_text(build(theme), encoding="utf-8")
    print("wrote", ", ".join(str(HERE / f"logo-{t}.svg") for t in THEMES))
