#!/usr/bin/env python3
"""emphasis.py - emphasis budget: how many separate things move at the same time, second by second.

Usage:
  python emphasis.py film.mp4 [--limit 3] [--max-share 0.20] [--strict] [--json] [--out report.json]

Reads the pixels of any MP4 at 10 samples per second. A block of the picture is 'moving' when enough of its pixels
change between two samples; neighbouring moving blocks form one focus. A move that covers more than half of the
frame (camera move, whole-frame transition) counts as ONE focus, never as many. Per second it keeps the busiest sample.

  seconds over the limit  = seconds whose busiest sample has more than --limit foci (default 3)
  WARN  when more than --max-share (default 20 %) of the seconds are over the limit; FAIL with --strict
  The limit and the share are starting values calibrated on real films (references/review.md), not laws: a film
  that is busy on purpose (a crowd, a data wall) is a choice, said in NOTE.md.

Blind spots: it counts regions, not importance (a big hero and a tiny cursor are one focus each), two things that
touch merge into one focus, and a slow drift under 16 levels per 0.1 s is not seen.
Exit: 0 ok or WARN, 1 FAIL (--strict only), 2 bad usage.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

SAMPLE_FPS = 10
LONG = 128          # analysis size of the long side (pixels)
BLOCK = 8           # pixels per block at that size
PIX_DIFF = 16       # a pixel moved when it changed by this many levels (of 255) between samples
BLOCK_SHARE = 0.10  # a block moves when this share of its pixels moved
MIN_BLOCKS = 2      # a focus is at least this many moving blocks (a lone block is a cursor or noise)
GLOBAL_SHARE = 0.5  # more than this share of the blocks moving = one global move


def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def size_of(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    try:
        w, h = [int(x) for x in r.stdout.strip().split(",")[:2]]
    except ValueError:
        die("ffprobe cannot read a video stream in " + path)
    return w, h


def samples(path, w, h):
    vf = "fps=%d,scale=%d:%d:flags=area,format=gray" % (SAMPLE_FPS, w, h)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-an", "-vf", vf, "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    n = w * h
    try:
        while True:
            b = p.stdout.read(n)
            if len(b) < n:
                break
            yield b
    finally:
        p.stdout.close()
        p.wait()


def foci(prev, cur, w, h):
    """Number of separate moving things between two gray frames (w x h, multiples of BLOCK)."""
    gw, gh = w // BLOCK, h // BLOCK
    need = BLOCK * BLOCK * BLOCK_SHARE
    on = set()
    for gy in range(gh):
        for gx in range(gw):
            c = 0
            for y in range(gy * BLOCK, gy * BLOCK + BLOCK):
                o = y * w + gx * BLOCK
                for x in range(BLOCK):
                    if abs(cur[o + x] - prev[o + x]) >= PIX_DIFF:
                        c += 1
            if c >= need:
                on.add((gx, gy))
    if len(on) > GLOBAL_SHARE * gw * gh:
        return 1
    seen, count = set(), 0
    for b in on:
        if b in seen:
            continue
        stack, size = [b], 0
        seen.add(b)
        while stack:
            x, y = stack.pop()
            size += 1
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    n = (x + dx, y + dy)
                    if n in on and n not in seen:
                        seen.add(n)
                        stack.append(n)
        if size >= MIN_BLOCKS:
            count += 1
    return count


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("film")
    ap.add_argument("--limit", type=int, default=3)
    ap.add_argument("--max-share", type=float, default=0.20)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    if not os.path.isfile(a.film):
        die("not found: " + a.film)
    if a.limit < 1 or not 0 <= a.max_share <= 1:
        die("--limit must be >= 1 and --max-share between 0 and 1")
    W, H = size_of(a.film)
    if W >= H:
        w, h = LONG, max(BLOCK, round(LONG * H / W / BLOCK) * BLOCK)
    else:
        h, w = LONG, max(BLOCK, round(LONG * W / H / BLOCK) * BLOCK)
    per, prev = [], None
    for fr in samples(a.film, w, h):
        if prev is not None:
            per.append(foci(prev, fr, w, h))
        prev = fr
    if not per:
        die("no frames decoded from " + a.film, 1)
    secs = [max(per[i:i + SAMPLE_FPS]) for i in range(0, len(per), SAMPLE_FPS)]
    over = [i for i, c in enumerate(secs) if c > a.limit]
    share = len(over) / len(secs)
    peak = max(secs)
    status = "PASS" if share <= a.max_share else ("FAIL" if a.strict else "WARN")
    rep = {"film": a.film, "limit": a.limit, "max_share": a.max_share, "seconds": len(secs), "per_second_peak": secs,
           "over_limit_seconds": over, "over_share": round(share, 3), "peak": peak, "mean_foci": round(sum(per) / len(per), 2), "status": status}
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1)
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        print("emphasis %s  %d s, mean %.2f foci at once, busiest second %d" % (os.path.basename(a.film), len(secs), rep["mean_foci"], peak))
        print("foci per second: " + " ".join(str(c) for c in secs))
        print("E1 emphasis budget  %s  %d of %d s (%.0f%%) have more than %d things moving at once (max %.0f%%)%s" % (
            status, len(over), len(secs), share * 100, a.limit, a.max_share * 100,
            "; seconds " + ",".join(str(i) for i in over[:12]) + ("..." if len(over) > 12 else "") if over else ""))
    sys.exit(1 if status == "FAIL" else 0)


if __name__ == "__main__":
    main()
