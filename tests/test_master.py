#!/usr/bin/env python3
"""test_master.py - offline tests of master.py (fixed-gain fallback) and gain.py (G1 uniform master gain).
Everything is synthesised (numpy, ffmpeg lavfi) in a temp folder and deleted. Needs numpy and ffmpeg; exit 0 = all passed.
Usage: python tests/test_master.py [--keep]
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave

try:
    import numpy as np
except ImportError:
    print("SKIP  numpy not installed")
    sys.exit(0)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "scripts")
PY = sys.executable
SR = 48000
results = []


def sh(args):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout + r.stderr


def expect(name, args, code, must=None, mustnot=None):
    rc, out = sh(args)
    ok = rc == code and (must is None or re.search(must, out, re.M) is not None) and (mustnot is None or re.search(mustnot, out, re.M) is None)
    results.append((name, ok))
    print("%s  %s" % ("PASS" if ok else "FAIL", name))
    if not ok:
        print("      exit %d (wanted %d)\n      %s" % (rc, code, out.strip().replace("\n", "\n      ")[-900:]))


def pink(rng, n):
    f = np.fft.rfft(rng.standard_normal(n))
    k = np.arange(len(f))
    k[0] = 1
    x = np.fft.irfft(f / np.sqrt(k), n)
    return np.clip(x / np.std(x), -2, 2)           # peaks at 2 sigma: a crest factor like speech, not like a lone noise burst


def film(path, tmp, hot):
    """24 s, loud speech-like bursts, a quiet pause with a -52 dB bed; hot=True adds near-full-scale clicks (crest factor too high for a linear +8 dB)."""
    rng = np.random.default_rng(3)
    n = SR * 24
    t = np.arange(n) / SR
    x = pink(rng, n) * 10 ** (-52 / 20)
    for a, b in ((0.5, 7.5), (13, 22)):
        i, j = int(a * SR), int(b * SR)
        x[i:j] += pink(rng, j - i) * (0.5 + 0.5 * np.sin(2 * np.pi * 3.5 * t[i:j]) ** 2) * 10 ** (-14 / 20)
    if hot:
        for tt in (3.0, 16.0, 19.5):
            x[int(tt * SR):int(tt * SR) + 40] += 0.95
    w = os.path.join(tmp, os.path.basename(path) + ".wav")
    with wave.open(w, "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(SR)
        f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    rc, out = sh(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=10:d=24", "-i", w, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", path])
    if rc:
        raise SystemExit("fixture failed: " + out[-300:])


def main():
    keep = "--keep" in sys.argv
    tmp = tempfile.mkdtemp(prefix="mp_master_")
    j = lambda f: os.path.join(tmp, f)
    try:
        film(j("calm.mp4"), tmp, hot=False)
        film(j("hot.mp4"), tmp, hot=True)
        G = lambda a, b, *x: [PY, os.path.join(S, "gain.py"), j(a), j(b)] + list(x)
        # a constant gain and a ridden one, made from the same source
        rc, out = sh(["ffmpeg", "-v", "error", "-y", "-i", j("calm.mp4"), "-c:v", "copy", "-af", "volume=3dB", j("const.mp4")])
        assert rc == 0, out
        rc, out = sh(["ffmpeg", "-v", "error", "-y", "-i", j("calm.mp4"), "-c:v", "copy", "-af", "volume=3dB,volume=10dB:enable='between(t,8,12)'", j("ride.mp4")])
        assert rc == 0, out
        expect("gain: one constant gain passes G1", G("calm.mp4", "const.mp4"), 0, r"^G1 .*PASS.*gain \+3\.\d\d dB")
        expect("gain: a quiet pause raised by 10 dB fails G1 and names the windows", G("calm.mp4", "ride.mp4"), 1, r"^G1 .*FAIL.*windows: .*\d+ s \+[6-9]\.\d dB.*riding|^G1 .*FAIL.*windows: ")
        expect("gain: the expected gain is the reference", G("calm.mp4", "const.mp4", "--expect-db", "3"), 0, r"expected")
        expect("gain: a wrong expected gain fails", G("calm.mp4", "const.mp4", "--expect-db", "-1"), 1, r"^G1 .*FAIL")
        expect("gain: the fade at the end is left out", G("calm.mp4", "const.mp4", "--fade", "30"), 0, r"^G1 .*WARN.*fewer than two usable windows")

        M = lambda a, b, *x: [PY, os.path.join(S, "master.py"), j(a), j(b)] + list(x)
        expect("master: a calm film stays on the linear pass and keeps one gain", M("calm.mp4", "calm_m.mp4", "--target", "web"), 0, r"linear gain[\s\S]*G1 uniform master gain PASS", r"fall back to dynamic")
        expect("master: a film that would force dynamic gain gets one fixed gain", M("hot.mp4", "hot_m.mp4"), 0, r"fall back to dynamic gain here; using one fixed gain[\s\S]*fixed gain\nG1 uniform master gain (PASS|WARN)")
        expect("master: the fixed-gain result keeps the pause where it was", G("hot.mp4", "hot_m.mp4"), 0, r"^G1 .*(PASS|WARN)", r"FAIL")
    finally:
        if keep:
            print("kept " + tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, ok in results if not ok]
    print("\n%d passed, %d failed" % (len(results) - len(bad), len(bad)))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
