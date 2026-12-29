#!/usr/bin/env python3
"""test_speech.py - offline tests of speech.py, picture.py, frames.py, plan.py, proof.py and the R7 gate of review.py.
Everything is synthesised (numpy, ffmpeg lavfi) in a temp folder and deleted. Needs numpy; exit 0 = all passed.
Usage: python tests/test_speech.py [--keep]
"""
from __future__ import annotations

import json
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
sys.path.insert(0, S)
PY = sys.executable
SR = 16000
results = []


def sh(args):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout + r.stderr


def expect(name, args, code, must=None):
    rc, out = sh(args)
    ok = rc == code and (must is None or re.search(must, out, re.M) is not None)
    results.append((name, ok))
    print("%s  %s" % ("PASS" if ok else "FAIL", name))
    if not ok:
        print("      exit %d (wanted %d)%s\n      %s" % (rc, code, "" if must is None else ", wanted /%s/" % must, out.strip().replace("\n", "\n      ")[-1200:]))


def check(name, ok):
    results.append((name, bool(ok)))
    print("%s  %s" % ("PASS" if ok else "FAIL", name))


def wav(path, x):
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def ff(*a):
    rc, out = sh(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + list(a))
    if rc:
        raise SystemExit("fixture failed: " + out[-400:])


def tone(f0, dur, amp):
    t = np.arange(int(dur * SR)) / SR
    return amp * sum(np.sin(2 * np.pi * f0 * k * t) / k for k in (1, 2, 3, 4)) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t)) / 2


def audio_fixtures(tmp):
    j = lambda n: os.path.join(tmp, n)
    rng = np.random.default_rng(7)
    words = [(1.0, 3.0), (3.6, 6.0), (6.8, 9.0)]                   # pauses: 3.0-3.6 and 6.0-6.8
    voice = np.zeros(10 * SR)
    for s, e in words:
        voice[int(s * SR): int(e * SR)] = tone(180, e - s, 0.30)
    voice += 0.0004 * rng.standard_normal(len(voice))
    bed = 0.004 * rng.standard_normal(len(voice))                  # constant bed, about -48 dBFS
    t = lambda x: int(x * SR)
    good = voice * 0.8 + bed
    wav(j("voice.wav"), voice)
    wav(j("mix_good.wav"), good)
    a = good.copy(); a[t(3.30): t(3.36)] += tone(60, 0.06, 0.4)[: t(0.06)]; wav(j("mix_kick.wav"), a)
    a = good.copy(); n = t(0.6); a[t(6.1): t(6.1) + n] += 0.03 * rng.standard_normal(n) * np.linspace(0, 1, n); wav(j("mix_rise.wav"), a)
    a = good.copy(); n = t(0.5); a[t(7.5): t(7.5) + n] += (0.3 * np.sin(2 * np.pi * 70 * np.arange(n) / SR) + 0.1 * rng.standard_normal(n)); wav(j("mix_impact.wav"), a)
    a = good.copy(); n = t(0.46); a[t(6.30): t(6.30) + n] += 0.15 * rng.standard_normal(n); wav(j("mix_cut.wav"), a)   # stops dead at 6.76, word at 6.80
    with open(j("words.json"), "w", encoding="utf-8") as f:
        json.dump({"words": [{"w": "palavra%d" % i, "s": s, "e": e} for i, (s, e) in enumerate(words)]}, f)
    with open(j("cues_ok.json"), "w", encoding="utf-8") as f:
        json.dump({"sfx": [{"t": 3.3, "kind": "tick", "gainDb": -30, "dur": 0.2}, {"t": 5.98, "kind": "pop", "gainDb": -32, "dur": 0.2}, {"t": 0.2, "kind": "riser", "dur": 0.7}]}, f)
    with open(j("cues_bad.json"), "w", encoding="utf-8") as f:
        json.dump({"sfx": [{"t": 7.5, "kind": "impact-hero", "gainDb": -3}, {"t": 4.2, "kind": "pop", "gainDb": -10}]}, f)
    for n, cue in (("soft", {"t": 4.2, "kind": "tick", "gainDb": -40, "dur": 0.2}), ("tail", {"t": 3.3, "kind": "pop", "gainDb": -32})):
        with open(j("cues_%s.json" % n), "w", encoding="utf-8") as f:
            json.dump({"sfx": [cue]}, f)
    for n, c in ((n, "cues_%s.json" % n) for n in ("ok", "bad", "soft", "tail")):
        with open(j("m_%s.json" % n), "w", encoding="utf-8") as f:
            json.dump({"voice": "voice.wav", "voice_start": 0.0, "words": "words.json", "cues": c}, f)


def video_fixtures(tmp):
    j = lambda n: os.path.join(tmp, n)
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    ff("-f", "lavfi", "-i", "mandelbrot=size=360x640:rate=30", "-t", "6", *enc, j("clip.mp4"))
    cap = "drawbox=x=40:y=520:w=280:h=50:color=0x103020@0.95:t=fill"           # a declared caption
    def film(name, extra=""):
        ff("-i", j("clip.mp4"), "-vf", cap + ("," + extra if extra else ""), *enc, j(name))
    film("v_clean.mp4")
    film("v_strip.mp4", "drawbox=x=0:y=0:w=30:h=640:color=black:t=fill:enable='between(t,2,3.5)'")
    film("v_strip4.mp4", "drawbox=x=0:y=0:w=14:h=640:color=black:t=fill:enable='between(t,2,3.5)'")   # 4 % of the width, real case: 44 px of 1080
    film("v_band.mp4", "drawbox=x=0:y=250:w=360:h=40:color=white@0.8:t=fill:enable='between(t,2,2.4)'")
    film("v_dim.mp4", "eq=brightness=-0.3:enable='between(t,2,2.6)'")
    film("v_blur.mp4", "gblur=sigma=10:enable='between(t,2,2.6)'")
    film("v_punch.mp4", "scale=w='360*(1+0.18*between(t,2,2.5))':h=-2:eval=frame,crop=360:640")
    ff("-f", "lavfi", "-i", "mandelbrot=size=360x640:rate=30:start_x=-0.2:start_y=0.65:start_scale=0.3:end_scale=0.05", "-t", "4", *enc, j("other.mp4"))
    ff("-i", j("clip.mp4"), "-t", "4", *enc, j("a4.mp4"))
    ff("-i", j("a4.mp4"), "-i", j("other.mp4"), "-i", j("a4.mp4"), "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0", *enc, j("v_repeat.mp4"))
    ff("-i", j("a4.mp4"), "-i", j("other.mp4"), "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0", *enc, j("v_norepeat.mp4"))
    with open(j("pm.json"), "w", encoding="utf-8") as f:
        json.dump({"source": "clip.mp4", "source_start": 0, "speech": [0, 6], "overlay_zones": [[0.0, 0.78, 1.0, 0.14]]}, f)
    with open(j("pm_rep.json"), "w", encoding="utf-8") as f:
        json.dump({"source": "clip.mp4", "source_start": 0, "speech": [0, 4]}, f)
    with open(j("pm_none.json"), "w", encoding="utf-8") as f:
        json.dump({"speech": [0, 4]}, f)
    # a/v parity: 6 s picture with 4 s of sound
    ff("-i", j("clip.mp4"), "-f", "lavfi", "-i", "sine=f=300:d=4:sample_rate=48000", "-t", "6", *enc, "-c:a", "aac", j("av_short.mp4"))
    ff("-i", j("clip.mp4"), "-f", "lavfi", "-i", "sine=f=300:d=6:sample_rate=48000", "-t", "6", *enc, "-c:a", "aac", j("av_ok.mp4"))


def main():
    keep = "--keep" in sys.argv
    tmp = tempfile.mkdtemp(prefix="motionproof-speech-")
    j = lambda n: os.path.join(tmp, n)
    try:
        audio_fixtures(tmp)
        SP = lambda f, m, *a: [PY, os.path.join(S, "speech.py"), j(f), "--manifest", j(m)] + list(a)
        expect("speech: clean mix passes S0-S7", SP("mix_good.wav", "m_ok.json"), 0, r"^S0 .*PASS[\s\S]*^S6 .*PASS[\s\S]*^RESULT PASS")
        expect("speech: a 60 ms kick in a pause fails S4", SP("mix_kick.wav", "m_ok.json"), 1, r"^S4 clicks in pauses\s+FAIL")
        expect("speech: music swelling in a pause fails S1", SP("mix_rise.wav", "m_ok.json"), 1, r"^S[1-4] .*FAIL")
        expect("speech: an effect under the words fails S6", SP("mix_impact.wav", "m_ok.json"), 1, r"^S6 .*FAIL")
        expect("speech: a sound that stops dead before a word fails S7", SP("mix_cut.wav", "m_ok.json"), 1, r"^S7 .*FAIL")
        expect("speech: a strong cue on a word fails S5", SP("mix_good.wav", "m_bad.json"), 1, r"^S5 .*FAIL.*impact-hero")
        expect("speech: a soft cue on a word fails S5 at any level", SP("mix_good.wav", "m_soft.json"), 1, r"^S5 .*FAIL.*tick at 4\.20")
        expect("speech: a tail that reaches the next word fails S5", SP("mix_good.wav", "m_tail.json"), 1, r"^S5 .*FAIL.*pop at 3\.30-3\.80s \(no dur")
        expect("speech: wrong voice offset is found with auto", SP("mix_good.wav", "m_ok.json", "--voice-start", "auto"), 0, r"voice stem at 0\.0\d\d s")
        from speech import compare_transcripts
        d, lost = compare_transcripts(["a", "gente", "vai", "fazer", "um", "sorteio"], ["a", "gente", "vai", "fazer", "sorteio"])
        check("speech: transcript compare finds the lost word", lost == ["um"] and 0 < d < 0.3)

        video_fixtures(tmp)
        PC = lambda f, m, *a: [PY, os.path.join(S, "picture.py"), j(f), "--manifest", j(m)] + list(a)
        expect("picture: clean film passes P0-P5", PC("v_clean.mp4", "pm.json"), 0, r"^P0 .*PASS[\s\S]*^P3 .*PASS[\s\S]*^P5 .*PASS[\s\S]*^RESULT PASS")
        expect("picture: a thin dark strip (4 % of the width) on a bright clip fails P1", PC("v_strip4.mp4", "pm.json"), 1, r"^P1 .*FAIL")
        expect("picture: a loose strip on the side fails P1 or P3", PC("v_strip.mp4", "pm.json"), 1, r"^P[13] .*FAIL")
        expect("picture: a light band fails the picture gates", PC("v_band.mp4", "pm.json"), 1, r"^P[23] .*FAIL")
        expect("picture: a dim fails P2", PC("v_dim.mp4", "pm.json"), 1, r"^P2 .*FAIL.*brightness")
        expect("picture: a blur fails P2", PC("v_blur.mp4", "pm.json"), 1, r"^P2 .*FAIL.*softer")
        expect("picture: a punch zoom fails the picture gates", PC("v_punch.mp4", "pm.json"), 1, r"^P[23] .*FAIL")
        expect("picture: footage that repeats fails P4", PC("v_repeat.mp4", "pm_rep.json"), 1, r"^P4 .*FAIL.*repeats")
        expect("picture: no repeat passes P4", PC("v_norepeat.mp4", "pm_rep.json"), 0, r"^P4 .*PASS")
        expect("picture: without a clip P0-P3 are reported as not measured", PC("v_clean.mp4", "pm_none.json"), 0, r"^P0 .*not measured")

        RV = lambda f, *a: [PY, os.path.join(S, "review.py"), j(f), "--out", j(f + "-r")] + list(a)
        expect("review: audio shorter than the picture fails R7", RV("av_short.mp4"), 1, r"^R7 a/v parity\s+FAIL.*cut short")
        expect("review: matching audio passes R7", RV("av_ok.mp4"), 1, r"^R7 a/v parity\s+PASS")   # exit 1 is R6: the test tone is not at -14 LUFS

        pk = j("pack")
        with open(j("vis.json"), "w", encoding="utf-8") as f:
            json.dump({"visual": [{"t": 2.0, "dur": 1.0, "kind": "badge", "bbox": [0.1, 0.8, 0.8, 0.1]}], "sfx": [{"t": 4.0, "kind": "pop"}]}, f)
        expect("frames: dense pack, entry strip and crops", [PY, os.path.join(S, "frames.py"), j("v_clean.mp4"), "--cues", j("vis.json"), "--out", pk, "--crop", "corner=0,0,0.5,0.2@1"], 0, r"pack .*sheets")
        check("frames: files written", all(os.path.isfile(os.path.join(pk, p)) for p in ("REVIEW.md", "index.json", "events/001.jpg", "crops/corner.png", "crops/badge_2.0_end.png")) and any(f.startswith("badge") for f in os.listdir(os.path.join(pk, "entries"))))

        expect("plan: free boxes around a protected face", [PY, os.path.join(S, "plan.py"), "--zones", "reels", "--protect", "0.2,0.2,0.6,0.35", "--text", "Participe do sorteio hoje", "--seconds", "2.5"], 0, r"free 1:[\s\S]*smallest type 34 px[\s\S]*text needs [\d.]+ s: fits")
        expect("proof: one verdict from review, speech and picture", [PY, os.path.join(S, "proof.py"), j("v_clean.mp4"), "--manifest", j("pm.json"), "--out", j("proof"), "--profile", os.path.join(ROOT, "profiles", "default-vertical.json")], 0, r"^R1 .*PASS[\s\S]*^P3 .*PASS[\s\S]*^RESULT PASS")
        check("proof: json and markdown written", os.path.isfile(j("proof/proof.json")) and "## Not measured" in open(j("proof/proof.md"), encoding="utf-8").read())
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
