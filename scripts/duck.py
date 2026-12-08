#!/usr/bin/env python3
"""duck.py - music that gets out of the way of the voice by a known amount, and the measurement that proves it.

Usage:
  python duck.py mix   --voice voice.wav --music music.wav --out mix.wav [--ducked-out music-ducked.wav] [--depth 12] [--attack 0.12] [--release 0.5] [--music-gain 0]
  python duck.py check --voice voice.wav --music music.wav --ducked music-ducked.wav [--depth 12] [--min-margin 10] [--music-gain 0]

mix    finds where the voice speaks (energy 40 dB under its peak and 8 dB over the room noise, gaps shorter than 0.35 s bridged), lowers the music by exactly
       --depth dB there (default 12), starting --attack seconds BEFORE the voice (look-ahead, the stems are known) and returning over
       --release seconds. Not a compressor: the depth does not change with how loud the voice is. Writes the mix; --ducked-out also
       keeps the music alone as it plays in the mix. Then run master.py on the film (this script does not normalise).
check  compares the music as it plays (--ducked) with the original under the voice windows:
         D1 depth    measured dB the music drops while the voice speaks, apart from the bed level --music-gain (within 2 dB of --depth)
         D2 margin   voice level minus music level inside those windows (at least --min-margin dB, default 10)
         D3 pumping  music change outside the windows (within 0.7 dB of 0, apart from the ramps)
       Works on any ducked music track, from this script or from the editor/Remotion project.
Blind spot: the voice windows come from energy, so a breath or a noise louder than that counts as voice, and the
margin is a level measure, not a judgement of intelligibility: listen once.
Exit: 0 ok, 1 check failed or ffmpeg failure, 2 bad usage.
"""
from __future__ import annotations

import argparse
import array
import math
import os
import subprocess
import sys
import tempfile

HOP = 0.01  # 100 gain frames per second


def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def pcm(path, sr=16000):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True)
    if r.returncode or not r.stdout:
        die("ffmpeg cannot read audio in " + path, 1)
    a = array.array("f")
    a.frombytes(r.stdout)
    return a


def rms_frames(a, sr=16000):
    n = int(sr * HOP)
    return [math.sqrt(sum(x * x for x in a[i:i + n]) / n) for i in range(0, len(a) - n + 1, n)]


def voice_windows(v):
    """Frames (100/s) where the voice speaks: above peak-40 dB and 8 dB over the room noise, gaps under 0.35 s bridged."""
    peak = max(v) if v else 0
    if peak <= 0:
        return [False] * 0
    floor = sorted(v)[len(v) // 20]  # 5th percentile = the room noise between words
    thr = max(peak * 0.01, 2.5 * floor)  # 40 dB under the peak, and at least 8 dB over the noise
    on = [x > thr for x in v]
    gap = int(0.35 / HOP)
    i = 0
    while i < len(on):
        if not on[i]:
            j = i
            while j < len(on) and not on[j]:
                j += 1
            if 0 < i and j < len(on) and j - i <= gap:
                for k in range(i, j):
                    on[k] = True
            i = j
        else:
            i += 1
    return on


def gain_curve(on, depth, attack, release):
    """Linear gain per frame: -depth dB while the voice speaks, slew-limited, started `attack` s early."""
    la = int(round(attack / HOP))
    ahead = [any(on[i:i + la + 1]) for i in range(len(on))]
    low = 10 ** (-depth / 20)
    down, up = (1 - low) * HOP / max(attack, HOP), (1 - low) * HOP / max(release, HOP)
    g, out = (low if ahead and ahead[0] else 1.0), []
    for f in ahead:
        g = max(low, g - down) if f else min(1.0, g + up)
        out.append(g)
    return out


def sh(args):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + args, capture_output=True, text=True)
    if r.returncode:
        die("ffmpeg failed: " + r.stderr[-500:], 1)


def do_mix(a):
    for p in (a.voice, a.music):
        if not os.path.isfile(p):
            die("not found: " + p)
    if a.depth <= 0 or a.attack < 0 or a.release <= 0:
        die("--depth and --release must be > 0, --attack >= 0")
    v = pcm(a.voice)
    on = voice_windows(rms_frames(v))
    if not any(on):
        die("no voice found in " + a.voice, 1)
    g = gain_curve(on, a.depth, a.attack, a.release)
    sr = 48000
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.music], capture_output=True, text=True).stdout.strip() or 0)
    n = int(dur * sr) + sr
    spf = int(sr * HOP)
    samples = array.array("f", bytes(4 * n))
    for i in range(n):
        k = min(i // spf, len(g) - 1)
        k2 = min(k + 1, len(g) - 1)
        samples[i] = g[k] + (g[k2] - g[k]) * ((i % spf) / spf)
    with tempfile.TemporaryDirectory(prefix="duck-") as tmp:
        raw = os.path.join(tmp, "gain.f32")
        with open(raw, "wb") as f:
            samples.tofile(f)
        ins = ["-i", a.music, "-f", "f32le", "-ar", "48000", "-ac", "1", "-i", raw, "-i", a.voice]
        head = ["[1:a]pan=stereo|c0=c0|c1=c0[gs]", "[0:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=%gdB[m]" % a.music_gain, "[m][gs]amultiply[md]"]
        tail = ["[2:a]aformat=sample_rates=48000:channel_layouts=stereo[vo]", "[md][vo]amix=inputs=2:normalize=0:duration=longest[mix]"]
        t = "%.3f" % max(dur, len(v) / 16000)
        sh(ins + ["-filter_complex", ";".join(head + tail), "-map", "[mix]", "-t", t, a.out])
        if a.ducked_out:
            sh(ins + ["-filter_complex", ";".join(head), "-map", "[md]", "-t", t, a.ducked_out])
    print("%s  music -%g dB under the voice (%d%% of the time), %.2f s ahead, %.2f s back" % (a.out, a.depth, round(100 * sum(on) / len(on)), a.attack, a.release))


def db(x):
    return 20 * math.log10(max(x, 1e-9))


def do_check(a):
    for p in (a.voice, a.music, a.ducked):
        if not os.path.isfile(p):
            die("not found: " + p)
    v, m, d = rms_frames(pcm(a.voice)), rms_frames(pcm(a.music)), rms_frames(pcm(a.ducked))
    on = voice_windows(v)
    n = min(len(on), len(m), len(d))
    skip = [False] * n  # steady state only: music is not yet ducked in the first 0.1 s of a window, and still returns for 0.7 s after it
    for i in range(1, n):
        if on[i] and not on[i - 1]:
            for k in range(max(0, i - int(0.3 / HOP)), min(n, i + int(0.1 / HOP))):
                skip[k] = True
        elif not on[i] and on[i - 1]:
            for k in range(i, min(n, i + int(0.7 / HOP))):
                skip[k] = True
    inside = [i for i in range(n) if on[i] and not skip[i] and m[i] > 1e-4]
    outside = [i for i in range(n) if not on[i] and not skip[i] and m[i] > 1e-4]
    if len(inside) < 20:
        die("fewer than 0.2 s of steady voice with music under it; nothing to measure", 1)
    ratio = lambda idx: sum(d[i] ** 2 for i in idx) ** 0.5 / max(sum(m[i] ** 2 for i in idx) ** 0.5, 1e-9)
    depth = -db(ratio(inside)) + a.music_gain  # the bed level set with --music-gain is not ducking
    margin = db(sum(v[i] ** 2 for i in inside) ** 0.5) - db(sum(d[i] ** 2 for i in inside) ** 0.5)
    drift = abs(db(ratio(outside))) if len(outside) >= 20 else None
    ok1, ok2, ok3 = abs(depth - a.depth) <= 2.0, margin >= a.min_margin, drift is None or drift <= 0.7
    print("D1 depth    %s  music drops %.1f dB under the voice (wanted %g +-2)" % ("PASS" if ok1 else "FAIL", depth, a.depth))
    print("D2 margin   %s  voice is %.1f dB above the music while it speaks (min %g)" % ("PASS" if ok2 else "FAIL", margin, a.min_margin))
    print("D3 pumping  %s  %s" % ("PASS" if ok3 else "FAIL", "the voice never pauses: no gaps to measure" if drift is None else "music changes %.2f dB between the voice windows (max 0.7)" % drift))
    print("RESULT " + ("PASS" if ok1 and ok2 and ok3 else "FAIL"))
    sys.exit(0 if ok1 and ok2 and ok3 else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    m = sub.add_parser("mix")
    m.add_argument("--voice", required=True); m.add_argument("--music", required=True); m.add_argument("--out", required=True)
    m.add_argument("--ducked-out"); m.add_argument("--depth", type=float, default=12); m.add_argument("--attack", type=float, default=0.12)
    m.add_argument("--release", type=float, default=0.5); m.add_argument("--music-gain", type=float, default=0)
    c = sub.add_parser("check")
    c.add_argument("--voice", required=True); c.add_argument("--music", required=True); c.add_argument("--ducked", required=True)
    c.add_argument("--depth", type=float, default=12); c.add_argument("--min-margin", type=float, default=10); c.add_argument("--music-gain", type=float, default=0)
    a = ap.parse_args()
    do_mix(a) if a.mode == "mix" else do_check(a)


if __name__ == "__main__":
    main()
