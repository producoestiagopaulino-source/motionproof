#!/usr/bin/env python3
"""master.py - bring a film's soundtrack to a delivery target and fade it out, video stream copied untouched.

Usage:
  python master.py in.mp4 out.mp4 [--target reels|tiktok|shorts|youtube|web|podcast|broadcast] [--fade 1.0] [--no-fade]
  python master.py in.wav out.wav [...]            audio-only files work the same way

Two-pass ffmpeg loudnorm (linear) to the target's integrated LUFS and true peak (data/targets.json), then (if the true peak is still over the target) an alimiter, re-measured up to 3 more times; exit 1 if it cannot get under.
loudnorm silently falls back to dynamic gain (it rides the level: pauses come up, a music bed rises under the breaths) when the linear pass
cannot hold the target. master.py asks for the mode used, switches to ONE fixed gain (target LUFS - measured LUFS) plus the limiter when
it is dynamic, and checks its own output with gain.py (G1: gain per 1 s window against the input, constant outside the fade); a window
more than 1 dB from the expected gain makes it redo the pass with the fixed gain, and exit 1 if a quiet window is still raised by more
than 1 dB (a limiter taking a loud window down is reported, not fatal). --dynamic-ok keeps loudnorm's dynamic fallback for material with
no voice or bed to protect.
Output length equals the input video length. A fade-out over the
last --fade seconds (default 1.0; 0.8-1.5 reads as an ending, shorter reads as a cut). Prints the measured result.
Exit: 0 ok, 1 ffmpeg failure or true peak above target, 2 bad usage.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")


def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def ff(args):
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats"] + args, capture_output=True, text=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--target", default="reels")
    ap.add_argument("--fade", type=float, default=1.0)
    ap.add_argument("--no-fade", action="store_true")
    ap.add_argument("--dynamic-ok", action="store_true", help="let loudnorm fall back to dynamic gain (it raises quiet parts; only for material without a voice or a bed to protect)")
    a = ap.parse_args()
    if not os.path.isfile(a.src):
        die("not found: " + a.src)
    with open(os.path.join(DATA, "targets.json"), encoding="utf-8") as f:
        targets = json.load(f)
    if a.target not in targets or a.target.startswith("_") or a.target == "tolerance_lu":
        die("unknown target " + a.target)
    T = targets[a.target]
    pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", a.src], capture_output=True, text=True)
    if pr.returncode:
        die("ffprobe failed: " + pr.stderr[:300])
    info = json.loads(pr.stdout)
    kinds = [s.get("codec_type") for s in info.get("streams", [])]
    if "audio" not in kinds:
        die("no audio stream in " + a.src)
    dur = float(info["format"]["duration"])
    lra = 11
    first = "loudnorm=I=%s:TP=%s:LRA=%s:print_format=json" % (T["lufs"], T["tp"], lra)
    r = ff(["-i", a.src, "-vn", "-af", first, "-f", "null", "-"])
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    if not m:
        die("loudnorm measure failed: " + r.stderr[-400:], 1)
    meas = json.loads(m.group(0))
    second = ("loudnorm=I=%s:TP=%s:LRA=%s:measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true"
              % (T["lufs"], T["tp"], lra, meas["input_i"], meas["input_tp"], meas["input_lra"], meas["input_thresh"], meas["target_offset"]))
    vdur = dur
    if "video" in kinds:
        pv = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "csv=p=0", a.src], capture_output=True, text=True)
        try:
            vdur = float(pv.stdout.strip().splitlines()[0])
        except (ValueError, IndexError):
            pass
    dur = vdur  # output length = input video length (loudnorm can pad the audio tail)
    tail = ""
    if not a.no_fade and a.fade > 0:
        tail = ",afade=t=out:st=%.3f:d=%.3f" % (max(0.0, dur - a.fade), min(a.fade, dur))
    gain_fixed = float(T["lufs"]) - float(meas["input_i"])
    # does the linear pass hold? loudnorm silently switches to dynamic gain when the target needs more headroom than the true peak allows
    r = ff(["-i", a.src, "-vn", "-af", second + ":print_format=json", "-f", "null", "-"])
    mt = re.search(r"\{[^{}]*\"normalization_type\"[^{}]*\}", r.stderr)
    kind = json.loads(mt.group(0)).get("normalization_type") if mt else None
    mode = "fixed" if kind == "dynamic" and not a.dynamic_ok else "linear"
    if mode == "fixed":
        print("note: loudnorm would fall back to dynamic gain here; using one fixed gain of %+.2f dB" % gain_fixed)

    def render(mode):
        base = second if mode == "linear" else "volume=%.3fdB" % gain_fixed
        # dBTP ceiling of the extra alimiter. None on the first try of a linear pass (loudnorm keeps the peak itself); a fixed gain
        # has nothing guarding the peak, so the limiter is in from the start (reading an overshoot of unlimited peaks would lower the ceiling far too much)
        lim = float(T["tp"]) - 0.5 if mode == "fixed" else None
        tp_out = lu_out = None
        for attempt in range(4):
            chain = base + ",aresample=48000"
            if lim is not None:
                chain += ",alimiter=limit=%.4f:level=false:attack=3:release=50" % (10 ** (lim / 20))
            chain += tail
            args = ["-y", "-i", a.src, "-af", chain, "-t", "%.3f" % dur]
            if "video" in kinds:
                args += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
            args.append(a.dst)
            r = ff(args)
            if r.returncode:
                die("ffmpeg failed: " + r.stderr[-600:], 1)
            r = ff(["-i", a.dst, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"])
            s = r.stderr[r.stderr.rfind("Summary:"):]
            lu = re.search(r"I:\s+(-?[\d.]+) LUFS", s)
            tp = re.search(r"Peak:\s+(-?[\d.]+) dBFS", s)
            lu_out, tp_out = (lu.group(1) if lu else None), (float(tp.group(1)) if tp else None)
            if tp_out is None or tp_out <= float(T["tp"]):
                break
            # still over the ceiling (dense track, AAC overshoot): limit harder, with a margin that grows each round
            lim = (float(T["tp"]) if lim is None else lim) - (tp_out - float(T["tp"])) - 0.3 * (attempt + 1)
        return lu_out, tp_out, lim

    def gain_check():
        """(status, detail) of gain.py on the written file; None when numpy is missing."""
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import gain
        except (ImportError, SystemExit):
            return None
        m = gain.measure(a.src, a.dst, 0.0 if a.no_fade else a.fade, expect_db=gain_fixed)
        return m["status"], m["detail"], m.get("max_rise_db", 0.0), m.get("max_drop_db", 0.0)

    lu_out, tp_out, lim = render(mode)
    chk = gain_check()
    if chk and chk[0] == "FAIL" and mode == "linear" and not a.dynamic_ok:
        print("note: the gain moved during the linear pass (" + chk[1].split(";")[0] + "); redoing with one fixed gain of %+.2f dB" % gain_fixed)
        mode = "fixed"
        lu_out, tp_out, lim = render(mode)
        chk = gain_check()
    print("%s  in %.1f LUFS -> out %s LUFS, true peak %s dBTP (target %s / %s)%s%s, %s gain" % (
        a.dst, float(meas["input_i"]), lu_out or "?", "?" if tp_out is None else "%.1f" % tp_out, T["lufs"], T["tp"],
        "" if a.no_fade else ", fade-out %.1f s" % a.fade, ", limiter %.1f dB" % lim if lim is not None else "", "dynamic (--dynamic-ok)" if (a.dynamic_ok and kind == "dynamic") else mode))
    if chk:
        print("G1 uniform master gain %s: %s" % chk[:2])
        if chk[3] > 3.0 and mode == "fixed":
            print("note: the limiter takes up to %.1f dB off the loud windows to keep the peak under %s dBTP at this gain: the mix has hits far above its body; lower them in the mix" % (chk[3], T["tp"]))
    else:
        print("G1 not measured (numpy missing: pip install numpy)")
    try:
        if lu_out is not None and abs(float(lu_out) - float(T["lufs"])) > float(targets.get("tolerance_lu", 1.5)):
            print("note: %s LUFS is %.1f LU from the target %s: the limiter has to take more off the peaks than the headroom allows (high crest factor); lower the loudest hits in the mix instead of mastering harder" % (lu_out, abs(float(lu_out) - float(T["lufs"])), T["lufs"]))
    except ValueError:
        pass
    if tp_out is None or tp_out > float(T["tp"]) + 0.05:
        die("true peak %s dBTP still above target %s after 4 passes" % (tp_out, T["tp"]), 1)
    if chk and chk[2] > 1.0 and not a.dynamic_ok:
        die("a quiet window is raised %.1f dB above the gain, even with a fixed gain: %s" % (chk[2], chk[1][:300]), 1)


if __name__ == "__main__":
    main()
