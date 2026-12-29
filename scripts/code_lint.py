#!/usr/bin/env python3
"""code_lint.py - read the SOURCE of a film or a page (Remotion/React .tsx/.jsx/.ts/.js, HTML, CSS) before rendering it and
list the patterns a contract forbids or that broke a reviewed film. Seconds instead of a render.

Usage:
  python code_lint.py PATH [PATH ...] [--forbid wipe,transition,...] [--brand ID] [--json]

Why: a contract that forbids "wipe, transition, sparkle" is audited on the declared cues and on the pixels of the render;
a scaleX on a yellow strip, a rotateX page flip or a <Sparkle/> left in the code is neither a cue nor always measurable, and
it was only found by a person looking at the finished film. Each check below comes from a defect that reached a review:
  family checks (FAIL when the family is in --forbid, else WARN):
    wipe        scaleX / scaleY animated on a bar, strip or box; clip-path inset/polygon; a mask gradient that moves
    transition  @remotion/transitions, TransitionSeries, wipe()/slide()/flip()/clockWipe()/iris()
    pageflip    rotateX / rotateY (a page or card turning; backfaceVisibility)
    sparkle     Star / Sparkle / Twinkle / Glitter / Glint components or classes, star polygons
    shake       Math.random or noise() inside a transform (a jittering camera)
  layout and asset checks (always reported):
    line_height  line-height under 1.12 (FAIL when the file has upper-case accented letters or text-transform uppercase:
                 the acute of the A hits the line above, the tail of the Q and the cedilla leave the strip)
    glyph_cut    overflow hidden within 15 lines of a font size >= 120 px (a big numeral cut into pieces)
    video_raw    <Video>/<OffthreadVideo>/<video> without trimBefore/startFrom (frame 0 of most renders is black or
                 still animating: copy the approved recipe; write trimBefore={0} to say the whole clip is meant)
    random       Math.random in a film (not seek-pure: a render, a still and a segment differ)
  brand checks (with --brand, ids in data/brands.json; contrato.py passes the contract's 'brand'):
    brand_site   the site of another brand (FAIL); hosts are compared whole, so sistemas.x.com.br is not x.com.br
    brand_color  a colour the brand refuses (FAIL) or warns about (WARN), as #hex, 0xhex or rgb()
A line that ends with the comment `lint-ok: <reason>` is skipped (say why the pattern is the idea).
Exit 0 no FAIL, 1 at least one FAIL, 2 bad usage.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

BRANDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "brands.json")
HOST = re.compile(r"(?<![\w@.-])(?:[a-z0-9-]+\.)+[a-z]{2,}", re.I)
EXT = (".tsx", ".jsx", ".ts", ".js", ".mjs", ".html", ".htm", ".css", ".vue", ".svelte")
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "out", ".next"}

FAMILY = [
    ("wipe", re.compile(r"scale[XY]\s*\((?!\s*-?\d+(\.\d+)?\s*\))|\bscale[XY]\s*:(?!\s*-?\d+(\.\d+)?\s*[,}])|clip-?path\s*[:=]\s*[\"'`{]*\s*(inset|polygon)|clipPath\s*:\s*[`\"']\s*(inset|polygon)|mask(Image|-image)?\s*[:=].*linear-gradient.*\$\{", re.I)),
    ("transition", re.compile(r"@remotion/transitions|\bTransitionSeries\b|\b(wipe|slide|flip|clockWipe|iris)\s*\(\s*[{)]")),
    ("pageflip", re.compile(r"rotate[XY]\s*\(|\brotate[XY]\s*:|backface-?visibility", re.I)),
    ("sparkle", re.compile(r"<\s*(Star|Stars|Sparkle\w*|Twinkle\w*|Glitter\w*|Glint\w*)\b|class(Name)?=[\"'][^\"']*\b(sparkle|twinkle|glitter|star)\b", re.I)),
    ("shake", re.compile(r"(translate|rotate)[^;\n]*\b(Math\.random|noise[23]?D?)\s*\(")),
]
LH = re.compile(r"(?:lineHeight|line-height|\blh)\s*[:=]\s*[\"'{]*\s*(\d*\.?\d+)\s*(px|em|rem|%)?")
FONT = re.compile(r"(?:fontSize|font-size|\bsize)\s*[:=]\s*[\"'{]*\s*(\d+(?:\.\d+)?)")
OVERFLOW = re.compile(r"overflow\s*[:=]\s*[\"'{]*\s*[\"']?(hidden|clip)")
VIDEO = re.compile(r"<\s*(OffthreadVideo|Video|video)\b")
ACCENT_CAPS_STRICT = re.compile(r"[ÁÀÂÃÉÊÍÓÔÕÚÇ]|text-transform\s*:\s*uppercase|textTransform\s*:\s*[\"']uppercase[\"']")


def files_of(paths):
    for p in paths:
        if os.path.isfile(p):
            yield p
        elif os.path.isdir(p):
            for root, dirs, names in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for n in sorted(names):
                    if n.lower().endswith(EXT):
                        yield os.path.join(root, n)
        else:
            raise FileNotFoundError(p)


def load_brands():
    with open(BRANDS, encoding="utf-8") as f:
        return json.load(f)


def wrong_sites(text, brand, table):
    """Hosts in the text that belong to another brand of the table. A brand without a site of ours (client work) has none."""
    own = table["brands"][brand]["site"]
    if not own:
        return []
    sites = [b["site"] for b in table["brands"].values() if b["site"]]
    hosts = [re.sub(r"^www\.", "", h.lower()) for h in HOST.findall(text)]
    return [h for h in hosts if h != own and any(h == s or h.endswith("." + s) for s in sites)]


def color_rx(hexa):
    r, g, b = (int(hexa[i:i + 2], 16) for i in (1, 3, 5))
    return re.compile(r"(#|\b0x)%s|rgba?\(\s*%d[\s,]+%d[\s,]+%d\b" % (hexa[1:], r, g, b), re.I)


def lint_text(path, text, forbid, brand=None, table=None):
    out = []
    lines = text.splitlines()
    caps = bool(ACCENT_CAPS_STRICT.search(text))
    add = lambda i, check, sev, msg: out.append({"file": path, "line": i + 1, "check": check, "status": sev, "detail": msg, "code": lines[i].strip()[:160]})
    b = table["brands"][brand] if brand else {}
    colors = [(h, color_rx(h), sev) for key, sev in (("color_fail", "FAIL"), ("color_warn", "WARN")) for h in b.get(key, [])]
    big = [i for i, ln in enumerate(lines) if any(float(m.group(1)) >= 120 for m in FONT.finditer(ln))]
    for i, ln in enumerate(lines):
        if "lint-ok" in ln:
            continue
        for fam, rx in FAMILY:
            if rx.search(ln):
                add(i, fam, "FAIL" if fam in forbid else "WARN", "%s pattern%s" % (fam, " (forbidden by the contract)" if fam in forbid else ""))
        for h in wrong_sites(ln, brand, table) if brand else []:
            add(i, "brand_site", "FAIL", "%s is not the site of %s: write %s" % (h, brand, b["site"]))
        if b.get("label_fail") and not ln.lstrip().startswith(("//", "/*", "{/*", "*")) and re.search(b["label_fail"], ln, re.I):
            add(i, "brand_label", "FAIL", "this film signs only as \"Project X\": take the rest of the name off the screen")
        for h, rx, sev in colors:
            if rx.search(ln):
                add(i, "brand_color", sev, "%s in a film of %s: %s" % (h, brand, table["color_hint"][h]))
        for m in LH.finditer(ln):
            v, unit = float(m.group(1)), m.group(2)
            if unit or v <= 0 or v >= 1.12 or v > 3:
                continue
            add(i, "line_height", "FAIL" if caps else "WARN", "line-height %g < 1.12%s" % (v, ": upper-case accents in this file collide with the line above or leave the strip" if caps else ""))
        if OVERFLOW.search(ln) and any(abs(i - b) <= 15 for b in big):
            add(i, "glyph_cut", "WARN", "overflow hidden near a font size >= 120 px: a big glyph is cut into pieces (look at the entry frames)")
        if VIDEO.search(ln):
            tag = "\n".join(lines[i:i + 12])
            tag = tag[:tag.find("/>") + 2] if "/>" in tag else tag[:tag.find(">") + 1]
            if not re.search(r"trimBefore|startFrom|currentTime|#t=", tag):
                add(i, "video_raw", "WARN", "video from its frame 0 (often black or still animating): run asset_probe.py and copy the approved recipe; trimBefore={0} marks the whole clip as meant")
        if re.search(r"\bMath\.random\s*\(", ln) and not path.lower().endswith(".css"):
            add(i, "random", "WARN", "Math.random: frames differ between renders and stills; use a seeded random")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--forbid", default="", help="comma list of families the contract forbids (their findings FAIL)")
    table = load_brands()
    ap.add_argument("--brand", choices=sorted(table["brands"]), help="check the site and the colours of this brand")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    forbid = {f.strip() for f in a.forbid.split(",") if f.strip()}
    found, n = [], 0
    try:
        for p in files_of(a.paths):
            n += 1
            with open(p, encoding="utf-8", errors="replace") as f:
                found += lint_text(p, f.read(), forbid, a.brand, table)
    except FileNotFoundError as e:
        print("error: not found: %s" % e, file=sys.stderr)
        sys.exit(2)
    fails = [x for x in found if x["status"] == "FAIL"]
    rep = {"files": n, "result": "FAIL" if fails else "PASS", "findings": found}
    if a.json:
        print(json.dumps(rep, ensure_ascii=False))
    else:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
        for x in found:
            print("%s %-11s %s:%d  %s  | %s" % (x["status"], x["check"], x["file"], x["line"], x["detail"], x["code"]))
        print("%d files, %d findings, %d FAIL" % (n, len(found), len(fails)))
        print("RESULT " + rep["result"])
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
