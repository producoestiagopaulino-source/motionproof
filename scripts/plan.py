#!/usr/bin/env python3
"""plan.py - plan motion graphics for a screen before building them (standard library only).

Usage:
  python plan.py --zones reels [--size 1080x1920] [--protect x,y,w,h ...] [--text "words on screen"] [--seconds S]

  --zones    preset of data/zones.json (platform margins as fractions of the frame)
  --protect  box (fractions 0-1: x,y,w,h) of what the graphics must not cover: a face, a product, the subject of the clip behind;
             repeat for several
Prints, in pixels: the platform-safe box, the free boxes left once the protected areas are taken out (largest first, with the
share of the frame), the smallest legal type size (3.1 % of the short side), the cover budget the picture gate enforces, and,
with --text, the reading time the text needs (0.5 s + characters / 17) against --seconds.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def split(box, hole):
    """Parts of box (x0,y0,x1,y1) left after removing hole (same form)."""
    x0, y0, x1, y1 = box
    hx0, hy0, hx1, hy1 = max(hole[0], x0), max(hole[1], y0), min(hole[2], x1), min(hole[3], y1)
    if hx0 >= hx1 or hy0 >= hy1:
        return [box]
    out = [(x0, y0, x1, hy0), (x0, hy1, x1, y1), (x0, hy0, hx0, hy1), (hx1, hy0, x1, hy1)]
    return [b for b in out if b[2] - b[0] > 1 and b[3] - b[1] > 1]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zones", default="reels")
    ap.add_argument("--size", default="1080x1920")
    ap.add_argument("--protect", action="append", default=[])
    ap.add_argument("--text")
    ap.add_argument("--seconds", type=float)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    with open(os.path.join(HERE, "..", "data", "zones.json"), encoding="utf-8") as f:
        zones = json.load(f)
    if a.zones not in zones:
        print("error: unknown zone preset %s (%s)" % (a.zones, ", ".join(k for k in zones if not k.startswith("_"))), file=sys.stderr)
        sys.exit(2)
    try:
        W, H = (int(v) for v in a.size.lower().split("x"))
        prot = [[float(v) for v in p.split(",")] for p in a.protect]
        assert all(len(p) == 4 for p in prot)
    except (ValueError, AssertionError):
        print("error: --size WxH and --protect x,y,w,h (fractions)", file=sys.stderr)
        sys.exit(2)
    Z = zones[a.zones]
    safe = (Z["left"] * W, Z["top"] * H, W - Z["right"] * W, H - Z["bottom"] * H)
    free = [safe]
    for x, y, w, h in prot:
        hole = (x * W, y * H, (x + w) * W, (y + h) * H)
        free = [p for b in free for p in split(b, hole)]
    free.sort(key=lambda b: -(b[2] - b[0]) * (b[3] - b[1]))
    short = min(W, H)
    res = {"frame": [W, H], "safe_box": [round(v) for v in safe], "safe_share": round((safe[2] - safe[0]) * (safe[3] - safe[1]) / (W * H), 3),
           "free_boxes": [{"box": [round(v) for v in b], "share": round((b[2] - b[0]) * (b[3] - b[1]) / (W * H), 3)} for b in free[:6]],
           "min_font_px": round(0.031 * short, 1), "cover_budget": 0.35}
    if a.text:
        need = 0.5 + len(a.text) / 17.0
        res["reading_s"] = round(need, 2)
        if a.seconds is not None:
            res["fits"] = a.seconds >= need
    if a.json:
        print(json.dumps(res, indent=1))
        return
    print("frame %dx%d, zones=%s: safe box x%d y%d to x%d y%d (%.0f %% of the frame)" % (W, H, a.zones, *res["safe_box"], 100 * res["safe_share"]))
    for k, b in enumerate(res["free_boxes"]):
        print("free %d: x%d y%d to x%d y%d  (%.0f %% of the frame)" % (k + 1, *b["box"], 100 * b["share"]))
    print("smallest type %.0f px; graphics may hide at most %.0f %% of the picture behind them" % (res["min_font_px"], 100 * res["cover_budget"]))
    if "reading_s" in res:
        print("text needs %.2f s%s" % (res["reading_s"], "" if "fits" not in res else (": fits in %.2f s" % a.seconds if res["fits"] else ": does NOT fit in %.2f s, cut words, not time" % a.seconds)))


if __name__ == "__main__":
    main()
