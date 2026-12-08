#!/usr/bin/env python3
"""asset_probe.py - look at a whole asset (video, animated logo, image with alpha) BEFORE putting it in a film.

Usage:
  python asset_probe.py asset.mp4 [--out DIR] [--recipes RECIPES.md] [--json]

Why: an existing asset reused raw breaks the film in ways no gate of the finished render names: frame 0 black (a one-frame
flash at the cut), the first second still animating (a logo spinning like a coin before it lands), a full opaque background
(a square halo over a different ground), a soundtrack that plays under the voice. Looking at two frames from the middle
misses all of it. This script reads EVERY frame and writes:
  - DIR/sheet.jpg     frame 0, 1, 2, six frames spread over the middle, the settle frame and the last frame (alpha over magenta)
  - DIR/probe.json    numbers below; findings as WARN lines
  - stdout            one line per fact, then the findings, then the approved recipe lines (if a recipes file names this asset)
Facts: size, fps, frames, duration, alpha (pix_fmt or the VP9 alpha_mode tag) and its opaque share, audio stream and its mean
level, blank frames at the head and tail, the frame where the motion settles for good, and the background colour at the corners.
Recipes: a markdown file (or $MOTIONPROOF_RECIPES) with one row per asset and its approved use (trim, freeze, fade, mask,
alpha, audio). Every line of it that names the asset file is printed: copy that recipe, do not invent a new one.
Exit 0 (findings are warnings to act on), 2 bad usage.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from review import frames_gray  # noqa: E402

MOVE = 4          # gray levels: a pixel that changed
SETTLE = 0.01     # share of changed pixels under which a frame counts as still
BLANK_STD = 3.0   # gray std under which a frame is blank (one flat colour)


def run(args):
    return subprocess.run(args, capture_output=True)


def die(msg):
    print("error: " + msg, file=sys.stderr)
    sys.exit(2)


def stream_info(path):
    r = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path])
    if r.returncode:
        die("ffprobe cannot read %s: %s" % (path, r.stderr.decode(errors="replace")[:300]))
    return json.loads(r.stdout)


def has_alpha(vs):
    tags = {k.lower(): str(v) for k, v in (vs.get("tags") or {}).items()}
    return "a" in vs.get("pix_fmt", "").replace("gray", "").replace("yuvj", "yuv") or tags.get("alpha_mode") == "1"


def decoder(vs):
    """VP8/VP9 keep alpha in a side channel only libvpx decodes."""
    if has_alpha(vs) and vs.get("codec_name") in ("vp8", "vp9"):
        return ["-c:v", "libvpx-vp9" if vs["codec_name"] == "vp9" else "libvpx"]
    return []


def analyse(path, vs, aw, ah):
    """Per frame: gray std, share of pixels changed from the previous frame."""
    std, moved, prev = [], [], None
    n = aw * ah
    dec = decoder(vs)
    # frames_gray takes no decoder option: run ffmpeg here when the asset needs libvpx
    if dec:
        p = subprocess.Popen(["ffmpeg", "-v", "error"] + dec + ["-i", path, "-an", "-vf", "scale=%d:%d:flags=area,format=gray" % (aw, ah), "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
        frames = iter(lambda: p.stdout.read(n), b"")
    else:
        p, frames = None, frames_gray(path, aw, ah)
    for fr in frames:
        if len(fr) < n:
            break
        m = sum(fr) / n
        std.append(max(0.0, sum(x * x for x in fr) / n - m * m) ** 0.5)
        moved.append(0.0 if prev is None else sum(1 for a, b in zip(fr, prev) if abs(a - b) >= MOVE) / n)
        prev = fr
    if p:
        p.wait()
    return std, moved


def alpha_share(path, vs, frame, w, h):
    """Share of opaque pixels (alpha > 128) in one frame."""
    r = run(["ffmpeg", "-v", "error"] + decoder(vs) + ["-i", path, "-vf", "select=eq(n\\,%d),scale=%d:%d,format=rgba,alphaextract,format=gray" % (frame, w, h), "-frames:v", "1", "-f", "rawvideo", "-"])
    b = r.stdout
    return round(sum(1 for v in b if v > 128) / len(b), 3) if b else None


def corner_colour(path, vs, frame):
    r = run(["ffmpeg", "-v", "error"] + decoder(vs) + ["-i", path, "-vf", "select=eq(n\\,%d),scale=16:16,format=rgb24" % frame, "-frames:v", "1", "-f", "rawvideo", "-"])
    b = r.stdout
    if len(b) < 16 * 16 * 3:
        return None
    px = [b[(y * 16 + x) * 3:(y * 16 + x) * 3 + 3] for y, x in ((0, 0), (0, 15), (15, 0), (15, 15))]
    return "#%02x%02x%02x" % tuple(sum(p[k] for p in px) // 4 for k in range(3))


def mean_volume(path):
    r = run(["ffmpeg", "-v", "info", "-i", path, "-vn", "-af", "volumedetect", "-f", "null", "-"])
    for line in r.stderr.decode(errors="replace").splitlines():
        if "mean_volume:" in line:
            try:
                return float(line.split("mean_volume:")[1].split("dB")[0])
            except ValueError:
                return None
    return None


def sheet(path, vs, picks, out, alpha):
    sel = "+".join("eq(n\\,%d)" % k for k in picks)
    cols = 6
    rows = (len(picks) + cols - 1) // cols
    tile = "scale=216:-2,tile=%dx%d:padding=6:color=0x202020" % (cols, rows)
    if alpha:
        fc = "[0:v]format=rgba[f];color=c=0xff00ff:s=%dx%d:r=%s[bg];[bg][f]overlay=shortest=1,select='%s',%s" % (int(vs["width"]), int(vs["height"]), vs.get("avg_frame_rate") or "30", sel, tile)
        args = ["ffmpeg", "-v", "error", "-y"] + decoder(vs) + ["-i", path, "-filter_complex", fc]
    else:
        args = ["ffmpeg", "-v", "error", "-y", "-i", path, "-vf", "select='%s',%s" % (sel, tile)]
    r = run(args + ["-fps_mode", "vfr", "-frames:v", "1", "-q:v", "3", out])
    return out if r.returncode == 0 and os.path.isfile(out) else None


def recipes_for(path, recipes):
    if not recipes or not os.path.isfile(recipes):
        return None
    name = os.path.basename(path).lower()
    with open(recipes, encoding="utf-8") as f:
        return [ln.rstrip() for ln in f if name in ln.lower()]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("asset")
    ap.add_argument("--out")
    ap.add_argument("--recipes", default=os.environ.get("MOTIONPROOF_RECIPES"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not os.path.isfile(a.asset):
        die("asset not found: " + a.asset)
    info = stream_info(a.asset)
    vs = next((s for s in info["streams"] if s.get("codec_type") == "video"), None)
    au = next((s for s in info["streams"] if s.get("codec_type") == "audio"), None)
    if not vs:
        die("no picture stream in " + a.asset)
    W, H = int(vs["width"]), int(vs["height"])
    num, den = (vs.get("avg_frame_rate") or "0/1").split("/")
    fps = float(num) / float(den) if float(den) else 0.0
    alpha = has_alpha(vs)
    aw, ah = (96, max(2, round(96 * H / W))) if W >= H else (max(2, round(96 * W / H)), 96)
    std, moved = analyse(a.asset, vs, aw, ah)
    n = len(std)
    if not n:
        die("no frame decoded from " + a.asset)
    still = n == 1
    blank = [s < BLANK_STD for s in std]
    head = next((i for i, b in enumerate(blank) if not b), n)
    tail = next((i for i, b in enumerate(reversed(blank)) if not b), n)
    settle = n - 1
    while settle > 0 and moved[settle] < SETTLE:
        settle -= 1
    content = min(head, n - 1)
    out = a.out or os.path.splitext(a.asset)[0] + "-probe"
    os.makedirs(out, exist_ok=True)
    picks = sorted({0, 1, 2, settle, n - 1} | {round(n * k / 7) for k in range(1, 7)}) if not still else [0]
    picks = [k for k in picks if 0 <= k < n]
    rep = {
        "asset": os.path.abspath(a.asset), "size": [W, H], "fps": round(fps, 3), "frames": n,
        "duration": round(n / fps, 3) if fps else None, "codec": vs.get("codec_name"), "pix_fmt": vs.get("pix_fmt"),
        "alpha": alpha, "alpha_opaque_share": alpha_share(a.asset, vs, content, aw, ah) if alpha else None,
        "audio": bool(au), "audio_mean_db": mean_volume(a.asset) if au else None,
        "blank_head_frames": head, "blank_tail_frames": tail, "settle_frame": settle,
        "settle_s": round(settle / fps, 3) if fps else None, "corner_colour": corner_colour(a.asset, vs, content),
        "sheet": sheet(a.asset, vs, picks, os.path.join(out, "sheet.jpg"), alpha), "sheet_frames": picks,
        "motion_per_s": [round(max(moved[i:i + max(1, int(fps))]) * 100, 1) for i in range(0, n, max(1, int(fps)))] if fps else [],
    }
    f = []
    if head:
        f.append("frame 0%s blank (%d frame%s): cut in at frame %d or later (trimBefore/startFrom), or fade the layer in over it" % ("-%d" % (head - 1) if head > 1 else "", head, "s" if head > 1 else "", head))
    if tail:
        f.append("last %d frame%s blank: end the use before frame %d or hold a frame before it (Freeze)" % (tail, "s" if tail > 1 else "", n - tail))
    if not still and settle > 0.25 * n:
        f.append("still animating until frame %d (%.2f s of %.2f s): everything before it is the asset's own move (spin, build). Look at the sheet: the approved use decides which part plays; freeze at or after frame %d to hold the finished state" % (settle, rep["settle_s"] or 0, rep["duration"] or 0, settle))
    if not alpha:
        f.append("no alpha: the picture has its own full background (corners %s); over a different ground it shows as a box. Use it full frame on that colour, a matching frame, or a version with alpha" % rep["corner_colour"])
    elif rep["alpha_opaque_share"] is not None and rep["alpha_opaque_share"] > 0.95:
        f.append("alpha channel present but %.0f%% opaque: effectively a full background" % (rep["alpha_opaque_share"] * 100))
    if au:
        f.append("has a soundtrack (mean %s dB): mute it (muted) or use it on purpose; a voice film mixes it under the contract" % rep["audio_mean_db"])
    rep["findings"] = f
    rec = recipes_for(a.asset, a.recipes)
    rep["recipes"] = rec
    with open(os.path.join(out, "probe.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1)
    if a.json:
        print(json.dumps(rep))
        return
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    print("asset    %s" % rep["asset"])
    print("picture  %dx%d, %s fps, %d frames, %s s, %s %s" % (W, H, rep["fps"], n, rep["duration"], rep["codec"], rep["pix_fmt"]))
    print("alpha    %s%s" % ("yes" if alpha else "no", "" if rep["alpha_opaque_share"] is None else ", %.0f%% opaque at frame %d" % (rep["alpha_opaque_share"] * 100, content)))
    print("audio    %s" % ("yes, mean %s dB" % rep["audio_mean_db"] if au else "no"))
    print("blank    head %d, tail %d frames" % (head, tail))
    print("settles  frame %d (%s s); motion %% per second: %s" % (settle, rep["settle_s"], " ".join("%g" % x for x in rep["motion_per_s"])))
    print("corners  %s" % rep["corner_colour"])
    print("sheet    %s (frames %s)" % (rep["sheet"], ",".join(map(str, picks))))
    for x in f:
        print("WARN     " + x)
    if rec is None:
        print("recipe   no recipes file given (--recipes or MOTIONPROOF_RECIPES)")
    elif not rec:
        print("recipe   none registered for %s: after the film is approved, add its use to the recipes file" % os.path.basename(a.asset))
    else:
        for ln in rec:
            print("RECIPE   " + ln.strip()[:400])


if __name__ == "__main__":
    main()
