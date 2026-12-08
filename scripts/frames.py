#!/usr/bin/env python3
"""frames.py - the review pack of a motion film: dense frames around every event, full-size crops of icons and logos.

Usage:
  python frames.py film.mp4 --cues cues.json [--fps 4] [--pad 0.5] [--times 12.5,40] [--crop NAME=x,y,w,h@t ...] [--out DIR]

A one-frame-per-second sheet cannot show a piece of a logo waiting before its entrance, an icon whose arc looks cut, or an
effect that lasts 0.3 s. This writes what a reviewer must look at, so that each sentence about the picture is about a frame:
  DIR/events/NNN.jpg        contact sheets (4 x 3) of frames every 1/fps s from pad s before to pad s after each cue
                            (cues "visual" and "sfx", --times); index in DIR/index.json (sheet -> frame times)
  DIR/crops/<name>.png      native-resolution crop, enlarged 2x (nearest) of every cue "visual" with a bbox at the middle and end
                            of its life, plus each --crop (x,y,w,h as 0-1 fractions or pixels, at time t)
  DIR/entries/<kind>_<t>.png  strip of the bbox of each "visual" cue at -0.25, -0.1, 0, +0.1, +0.25, +0.5 s: a partial object
                            before the entrance, or one that pops whole, shows at a glance
Writes DIR/REVIEW.md with the questions to answer for every file. No gate: these are for eyes (picture.py measures the rest).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys


def run(args):
    r = subprocess.run(args, capture_output=True)
    if r.returncode:
        print("error: " + r.stderr.decode("utf-8", "replace")[-300:], file=sys.stderr)
        sys.exit(2)


def size(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json", path], capture_output=True, text=True)
    d = json.loads(r.stdout)
    return int(d["streams"][0]["width"]), int(d["streams"][0]["height"]), float(d["format"]["duration"])


def frame(film, t, out, vf):
    run(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % max(0.0, t), "-i", film, "-frames:v", "1", "-vf", vf, out])


def box_px(b, W, H):
    x, y, w, h = b
    if max(b) <= 1.0:
        x, y, w, h = x * W, y * H, w * W, h * H
    x, y = max(0, int(x)), max(0, int(y))
    return x, y, max(2, min(int(w) // 2 * 2, W - x)), max(2, min(int(h) // 2 * 2, H - y))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("film")
    ap.add_argument("--cues")
    ap.add_argument("--fps", type=float, default=4.0)
    ap.add_argument("--pad", type=float, default=0.5)
    ap.add_argument("--times")
    ap.add_argument("--crop", action="append", default=[])
    ap.add_argument("--max-frames", type=int, default=240)
    ap.add_argument("--out")
    a = ap.parse_args()
    if not os.path.isfile(a.film):
        print("error: film not found", file=sys.stderr)
        sys.exit(2)
    W, H, dur = size(a.film)
    out = a.out or os.path.splitext(a.film)[0] + "-pack"
    for d in ("events", "crops", "entries", "_tmp"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    sfx, vis = [], []
    if a.cues:
        with open(a.cues, encoding="utf-8") as f:
            c = json.load(f)
        sfx = [x for x in c.get("sfx", []) if isinstance(x.get("t"), (int, float))]
        vis = [x for x in c.get("visual", []) if isinstance(x.get("t"), (int, float))]
    extra = [float(t) for t in a.times.split(",")] if a.times else []
    events = sorted({round(float(x["t"]), 2) for x in sfx + vis} | set(extra))
    # windows around the events, merged
    step = 1.0 / a.fps
    times = set()
    for t in events:
        k = int(round(a.pad / step))
        for j in range(-k, k + 1):
            tt = round(t + j * step, 3)
            if 0 <= tt < dur:
                times.add(tt)
    times = sorted(times)
    if len(times) > a.max_frames:
        step_ = len(times) / a.max_frames
        times = [times[int(i * step_)] for i in range(a.max_frames)]
    index = {}
    cols, rows = 4, 3
    per = cols * rows
    tw = 270 if H > W else 480
    for s in range(0, len(times), per):
        chunk = times[s:s + per]
        files = []
        for j, t in enumerate(chunk):
            p = os.path.join(out, "_tmp", "%05d.jpg" % (s + j))
            frame(a.film, t, p, "scale=%d:-2" % tw)
            files.append(p)
        sheet = os.path.join(out, "events", "%03d.jpg" % (s // per + 1))
        cmd = ["ffmpeg", "-v", "error", "-y"]
        for p in files:
            cmd += ["-i", p]
        stack = "".join("[%d:v]" % i for i in range(len(files)))
        c = min(cols, len(files))
        r = (len(files) + c - 1) // c
        lay = "|".join("%d_%d" % ((i % c) * tw, (i // c) * (int(tw * H / W))) for i in range(len(files)))
        if len(files) == 1:
            run(cmd + ["-frames:v", "1", sheet])
        else:
            run(cmd + ["-filter_complex", "%sxstack=inputs=%d:layout=%s" % (stack, len(files), lay), "-frames:v", "1", sheet])
        index["events/%03d.jpg" % (s // per + 1)] = chunk
    # crops
    jobs = []
    for c in vis:
        if c.get("bbox"):
            nm = "%s_%.1f" % (c.get("kind", "visual"), c["t"])
            life = float(c.get("dur", 2.0))
            jobs += [(nm + "_mid", c["bbox"], c["t"] + life / 2), (nm + "_end", c["bbox"], c["t"] + life)]
            x, y, w, h = box_px(c["bbox"], W, H)
            strip = []
            for k, off in enumerate((-0.25, -0.1, 0.0, 0.1, 0.25, 0.5)):
                p = os.path.join(out, "_tmp", "e%s_%d.png" % (nm, k))
                frame(a.film, c["t"] + off, p, "crop=%d:%d:%d:%d,scale=-2:240:flags=neighbor" % (w, h, x, y))
                strip.append(p)
            cmd = ["ffmpeg", "-v", "error", "-y"]
            for p in strip:
                cmd += ["-i", p]
            run(cmd + ["-filter_complex", "hstack=inputs=%d" % len(strip), "-frames:v", "1", os.path.join(out, "entries", nm + ".png")])
    for spec in a.crop:
        try:
            nm, rest = spec.split("=", 1)
            box, t = rest.split("@")
            jobs.append((nm, [float(v) for v in box.split(",")], float(t)))
        except ValueError:
            print("error: --crop NAME=x,y,w,h@t", file=sys.stderr)
            sys.exit(2)
    for nm, b, t in jobs:
        x, y, w, h = box_px(b, W, H)
        frame(a.film, min(t, dur - 0.05), os.path.join(out, "crops", nm + ".png"), "crop=%d:%d:%d:%d,scale=iw*2:ih*2:flags=neighbor" % (w, h, x, y))
    for f in os.listdir(os.path.join(out, "_tmp")):
        os.remove(os.path.join(out, "_tmp", f))
    os.rmdir(os.path.join(out, "_tmp"))
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, indent=1)
    with open(os.path.join(out, "REVIEW.md"), "w", encoding="utf-8") as f:
        f.write("# Review pack\n\nFilm: %s (%dx%d, %.1f s). %d frames at %g fps around %d events.\n\n" % (os.path.basename(a.film), W, H, dur, len(times), a.fps, len(events)))
        f.write("Describe every file in one sentence before judging anything.\n\n## events/*.jpg\nFrame times of each sheet are in index.json (left to right, top to bottom). For each event: what is on screen, what moves, is it the client's content or an effect of ours? List every effect that shows while a person talks.\n\n")
        f.write("## entries/*.png\nSix frames of one cue's box (-0.25, -0.1, 0, +0.1, +0.25, +0.5 s). Is anything of the object visible before 0? Does it enter whole or in pieces?\n\n## crops/*.png\nNative size, enlarged 2x. Is every stroke closed or clearly meant open (an open arc reads as cut)? Is the logo the original, whole and not clipped?\n")
    print("pack %s: %d sheets, %d crops, %d entry strips; read %s" % (out, len(index), len(jobs), len(vis), os.path.join(out, "REVIEW.md")))


if __name__ == "__main__":
    main()
