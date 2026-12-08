#!/usr/bin/env python3
"""blind.py - blind A/B review of two versions of a film: nobody sees which is which until they have chosen.

Usage:
  python blind.py prepare A.mp4 B.mp4 --out review-ab [--seed N]
  python blind.py reveal review-ab --pick left|right|tie [--note "why"]

prepare  copies both films into <out>/ as left.mp4 and right.mp4 in a random order, with names, tags and encoder
         strings stripped (streams copied, nothing re-encoded), and writes <out>/compare.html: both videos side by side,
         one play button, so a person sees them at the same moment. The answer key goes OUTSIDE the folder, in
         <out>.key.json: give the reviewer (a person or an agent) the folder only, never the key.
         It warns when the two films differ in length (over 0.5 s) or loudness (over 1 LU): the louder one wins
         blind tests, so fix that first (master.py).
reveal   after the pick, prints which original won and the ledger command that records it.
Exit: 0 ok, 2 bad usage.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys

HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Blind A/B</title><style>
body{margin:0;background:#101010;color:#eee;font:16px/1.4 Arial,sans-serif;text-align:center}
.row{display:flex;gap:16px;justify-content:center;padding:16px}.row div{flex:0 1 46%%}
video{width:100%%;max-height:78vh;background:#000}button{font-size:18px;padding:10px 28px;margin:8px}
</style></head><body><h3>Which film is better? Watch both, then choose.</h3>
<div class="row"><div><video id="l" src="left.mp4" muted playsinline></video><button onclick="sound('l')">Sound: left</button></div>
<div><video id="r" src="right.mp4" muted playsinline></video><button onclick="sound('r')">Sound: right</button></div></div>
<button onclick="play()">Play both</button><button onclick="seek(0)">Restart</button>
<p>Left and right are in random order. Write your pick (left, right or tie) and one sentence why.</p>
<script>const l=document.getElementById('l'),r=document.getElementById('r');
function play(){l.currentTime=r.currentTime=Math.min(l.currentTime,r.currentTime);l.play();r.play()}
function seek(t){l.currentTime=r.currentTime=t}
function sound(w){l.muted=r.muted=true;(w==='l'?l:r).muted=false}</script></body></html>
"""


def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def info(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        dur = float(r.stdout.strip())
    except ValueError:
        die("ffprobe cannot read " + path)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"I:\s+(-?[\d.]+) LUFS", r.stderr[r.stderr.rfind("Summary:"):])
    return dur, float(m.group(1)) if m else None


def prepare(a):
    for p in (a.a, a.b):
        if not os.path.isfile(p):
            die("not found: " + p)
    if os.path.abspath(a.a) == os.path.abspath(a.b):
        die("A and B are the same file")
    (da, la), (db, lb) = info(a.a), info(a.b)
    if abs(da - db) > 0.5:
        print("warning: lengths differ (%.1f s vs %.1f s); a reviewer will notice which is which" % (da, db))
    if la is not None and lb is not None and abs(la - lb) > 1.0:
        print("warning: loudness differs (%.1f vs %.1f LUFS); the louder film wins blind tests, master both to the same target first" % (la, lb))
    rng = random.Random(a.seed) if a.seed is not None else random.SystemRandom()
    pair = [a.a, a.b]
    rng.shuffle(pair)
    out = os.path.abspath(a.out)
    if os.path.exists(out) and os.listdir(out):
        die("%s is not empty" % out)
    os.makedirs(out, exist_ok=True)
    for side, src in zip(("left", "right"), pair):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-map", "0:v:0", "-map", "0:a?", "-c", "copy",
                            "-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
                            "-movflags", "+faststart", os.path.join(out, side + ".mp4")], capture_output=True, text=True)
        if r.returncode:
            die("ffmpeg failed on %s: %s" % (src, r.stderr[-400:]), 1)
    with open(os.path.join(out, "compare.html"), "w", encoding="utf-8") as f:
        f.write(HTML % ())
    key = out.rstrip(os.sep + "/") + ".key.json"
    with open(key, "w", encoding="utf-8") as f:
        json.dump({"left": os.path.abspath(pair[0]), "right": os.path.abspath(pair[1])}, f, indent=1)
    print("blind pair ready: %s (left.mp4, right.mp4, compare.html)" % out)
    print("key (do not show the reviewer): %s" % key)


def reveal(a):
    out = os.path.abspath(a.folder).rstrip(os.sep + "/")
    key = out + ".key.json"
    if not os.path.isfile(key):
        die("answer key not found: " + key)
    with open(key, encoding="utf-8") as f:
        k = json.load(f)
    if a.pick == "tie":
        print("tie between %s and %s%s" % (k["left"], k["right"], "  (%s)" % a.note if a.note else ""))
        return
    won, lost = (k["left"], k["right"]) if a.pick == "left" else (k["right"], k["left"])
    print("picked %s: %s%s" % (a.pick, won, "  (%s)" % a.note if a.note else ""))
    print("not picked: " + lost)
    nm = lambda p: os.path.splitext(os.path.basename(p))[0]
    print('record it: python ledger.py verdict --film %s --verdict approved --note "won the blind A/B against %s"' % (nm(won), nm(lost)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("a"); p.add_argument("b"); p.add_argument("--out", required=True); p.add_argument("--seed", type=int)
    r = sub.add_parser("reveal")
    r.add_argument("folder"); r.add_argument("--pick", required=True, choices=["left", "right", "tie"]); r.add_argument("--note")
    a = ap.parse_args()
    prepare(a) if a.mode == "prepare" else reveal(a)


if __name__ == "__main__":
    main()
