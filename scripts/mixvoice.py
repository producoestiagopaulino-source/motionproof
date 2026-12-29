#!/usr/bin/env python3
"""mixvoice.py - the reference mix of a film with a voice: the rules that make S1-S6, R6 and G1 pass, applied in one pass
instead of rediscovered one remix at a time (references/speech.md, "Mixing a voice film").

Usage:
  python mixvoice.py --voice voice.wav --music bed.mp3 --duration 38.0 --out mix.wav
                     [--voice-at 0.4] [--sfx sfx.json] [--gap 22] [--fade S] [--video film-video.mp4 --mux film-pre.mp4]

What it does:
  voice   untouched: one constant gain (0 dB), only delayed to --voice-at
  bed     band-pass 220-1800 Hz, fast leveler (dynaudnorm 180 ms, at most +12 dB), soft limiter, second short leveler, then ONE
          gain so its loudness sits --gap LU under the voice (default 22): no kick or hat transient left to click in a pause
          (S3/S4), no swell in a pause (S1)
  sfx     sfx.json = [{"t": 3.2, "file": "pop.wav"}]: each cut to 0.2 s with a 30 ms fade, its peak set --sfx-db under the
          voice peak (default -32 dB). Never on a word: before or after the speech, or in a pause at that level (S4/S3 catch a louder one)
  end     linear fade of the bed over --fade s ending at --duration. Default: measured on the bed, the longest that R6 accepts
          at this --gap (a lower bed goes silent sooner in a fade), at most 1.3 s; a warning when the bed is too low for any
  output  48 kHz stereo WAV of exactly --duration s; with --video and --mux, the film before mastering (video copied):
          give that file to master.py (fixed gain, --no-fade) and to the manifest as master_input (G1, S gates read it)
Exit 0 written, 1 ffmpeg failed, 2 bad usage.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile

from review import SILENT_DB, TAIL_MAX, audio_env, load


def ff(args):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-y"] + args, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    return r.returncode, r.stderr


def lufs(path):
    rc, err = ff(["-i", path, "-af", "ebur128", "-f", "null", "-"])
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    return float(m[-1]) if m else None


def peak(path):
    rc, err = ff(["-i", path, "-af", "volumedetect", "-f", "null", "-"])
    m = re.search(r"max_volume:\s+(-?[\d.]+) dB", err)
    return float(m.group(1)) if m else None


def auto_fade(bed, gain):
    """-> (longest linear fade up to 1.3 s whose end R6 still hears, True), or (0.2, False) when the bed is too low for any.
    Reads the bed the way R6 does; gain takes it to its level in the mastered film. 1 dB and one window are kept in reserve."""
    env, hop = audio_env(bed)
    for f in [x / 100 for x in range(130, 19, -5)]:
        loud = [k for k, v in enumerate(reversed(env[-30:])) if v + gain + 20 * math.log10(min(1.0, (k + 0.5) * hop / f)) >= SILENT_DB + 1]
        if loud and loud[0] * hop <= TAIL_MAX - hop + 1e-9:
            return f, True
    return 0.2, False


def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--voice", required=True)
    ap.add_argument("--music", required=True)
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--voice-at", type=float, default=0.0)
    ap.add_argument("--sfx")
    ap.add_argument("--gap", type=float, default=22.0, help="LU between the voice and the bed")
    ap.add_argument("--sfx-db", type=float, default=-32.0, help="sfx peak against the voice peak")
    ap.add_argument("--fade", type=float, help="seconds (default: computed from the bed and --gap so that R6 passes)")
    ap.add_argument("--video")
    ap.add_argument("--mux")
    a = ap.parse_args()
    for p in (a.voice, a.music, a.video):
        if p and not os.path.isfile(p):
            die("not found: " + p)
    if bool(a.video) != bool(a.mux):
        die("--video and --mux go together")
    D = a.duration
    sfx = []
    if a.sfx:
        with open(a.sfx, encoding="utf-8") as f:
            sfx = json.load(f)
        base = os.path.dirname(os.path.abspath(a.sfx))
        for s in sfx:
            s["file"] = s["file"] if os.path.isabs(s["file"]) else os.path.join(base, s["file"])
            if not os.path.isfile(s["file"]) or not isinstance(s.get("t"), (int, float)):
                die("sfx entry needs t and an existing file: %s" % s)
    tmp = tempfile.mkdtemp(prefix="mixvoice-")
    try:
        bed = os.path.join(tmp, "bed.wav")
        chain = ("aresample=48000,aformat=channel_layouts=stereo,atrim=0:%.3f,asetpts=N/SR/TB,highpass=f=220,lowpass=f=1800,"
                 "dynaudnorm=f=180:g=5:m=4,alimiter=limit=0.7:attack=5:release=60:level=false,dynaudnorm=f=100:g=3:m=2" % D)
        rc, err = ff(["-stream_loop", "-1", "-i", a.music, "-af", chain, "-t", "%.3f" % D, bed])
        if rc:
            die("bed: " + err[-400:], 1)
        vl, bl, vp = lufs(a.voice), lufs(bed), peak(a.voice)
        if None in (vl, bl, vp):
            die("cannot measure voice or bed loudness", 1)
        bed_gain = vl - a.gap - bl
        if a.fade is None:
            a.fade, ok = auto_fade(bed, bed_gain + load("targets.json")["reels"]["lufs"] - vl)
            if not ok:
                print("warn: a bed %.0f LU under the voice is near R6's silence level by itself: lower --gap or R6 may fail on a silent tail" % a.gap, file=sys.stderr)
        ins = ["-i", a.voice, "-i", bed]
        fc = ["[0:a]aresample=48000,aformat=channel_layouts=stereo,adelay=%d|%d[v]" % (a.voice_at * 1000, a.voice_at * 1000),
              "[1:a]volume=%.2fdB,afade=t=out:st=%.3f:d=%.3f:curve=tri[b]" % (bed_gain, max(0.0, D - a.fade), a.fade)]
        labels = ["[v]", "[b]"]
        for k, s in enumerate(sfx):
            sp = peak(s["file"])
            g = (vp + a.sfx_db - sp) if sp is not None else a.sfx_db
            ins += ["-i", s["file"]]
            fc.append("[%d:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:0.2,afade=t=out:st=0.17:d=0.03,volume=%.2fdB,adelay=%d|%d[s%d]"
                      % (k + 2, g, s["t"] * 1000, s["t"] * 1000, k))
            labels.append("[s%d]" % k)
        fc.append("%samix=inputs=%d:normalize=0:duration=longest,apad,atrim=0:%.3f[out]" % ("".join(labels), len(labels), D))
        rc, err = ff(ins + ["-filter_complex", ";".join(fc), "-map", "[out]", "-c:a", "pcm_s16le", "-ar", "48000", a.out])
        if rc:
            die("mix: " + err[-400:], 1)
        if a.mux:
            rc, err = ff(["-i", a.video, "-i", a.out, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-shortest", a.mux])
            if rc:
                die("mux: " + err[-400:], 1)
        print("voice %.1f LUFS (constant gain), bed %.1f LUFS after leveling -> gain %.1f dB (%.0f LU under), %d sfx at %+.0f dB to the voice peak, fade %.2f s"
              % (vl, bl, bed_gain, a.gap, len(sfx), a.sfx_db, a.fade))
        print("wrote " + a.out + (" and " + a.mux if a.mux else ""))
    finally:
        for n in os.listdir(tmp):
            os.remove(os.path.join(tmp, n))
        os.rmdir(tmp)


if __name__ == "__main__":
    main()
