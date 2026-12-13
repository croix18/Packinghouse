"""Check every text colour against the surfaces it sits on, in both themes (WCAG AA: 4.5:1 for text).

    python3 tools/contrast.py

Reads the tokens from site/assets/ph.css. Translucent fills (the chips) are blended over the ground and the cards first.
Exits 1 if any pair is under 4.5:1.
"""

import re
import sys
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "site" / "assets" / "ph.css").read_text()


def tokens(block):
    return dict(re.findall(r"--([a-z-]+):\s*([^;]+);", block))


light = tokens(CSS[CSS.index(":root{"):CSS.index("@media (prefers-color-scheme:dark)")])
dark = tokens(CSS[CSS.index(':root[data-theme="dark"]{'):CSS.index("*{box-sizing")])


def rgba(v):
    v = v.strip()
    if v.startswith("#"):
        h = v[1:]
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (1.0,)
    m = re.match(r"rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)", v)
    return (int(m[1]), int(m[2]), int(m[3]), float(m[4]))


def over(top, base):
    a = top[3]
    return tuple(round(top[i] * a + base[i] * (1 - a)) for i in range(3)) + (1.0,)


def lum(c):
    def ch(x):
        x /= 255
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])


def ratio(a, b):
    la, lb = sorted([lum(a), lum(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


bad = 0
for name, t in (("light", light), ("dark", dark)):
    ground, paper, raised = rgba(t["ground"]), rgba(t["paper"]), rgba(t["raised"])
    surfaces = {"ground": ground, "paper": paper, "raised": raised,
                "chip on ground": over(rgba(t["chip"]), ground), "chip on paper": over(rgba(t["chip"]), paper),
                "leaf-soft": over(rgba(t["leaf-soft"]), paper)}
    pairs = [(fg, s) for fg in ("ink", "muted", "link") for s in surfaces]
    checks = [(f"{fg} on {s}", rgba(t[fg]), surfaces[s]) for fg, s in pairs]
    checks += [("on-citrus on citrus", rgba(t["on-citrus"]), rgba(t["citrus"])),
               ("chip-on-ink on chip-on", rgba(t["chip-on-ink"]), rgba(t["chip-on"])),
               ("ink on citrus-soft", rgba(t["ink"]), over(rgba(t["citrus-soft"]), paper)),
               ("pin number on leaf", paper, rgba(t["leaf"]))]
    for label, fg, bg in checks:
        r = ratio(fg, bg)
        flag = "" if r >= 4.5 else "  <-- under 4.5"
        bad += r < 4.5
        print(f"{name:5} {label:28} {r:5.2f}{flag}")
sys.exit(1 if bad else 0)
