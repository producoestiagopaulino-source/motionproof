#!/usr/bin/env python3
"""test_preflight.py - offline tests of the tools that run BEFORE the final render: asset_probe.py, code_lint.py, the R8/R9
gates of review.py, contrato.py --lint with source and assets, pipeline.py (cache, stop, timing) and mixvoice.py.
Synthetic fixtures (ffmpeg lavfi) in a temp folder, deleted at the end. Exit 0 = all passed.
Usage: python tests/test_preflight.py [--keep]
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "scripts")
PY = sys.executable
results = []


def run(args, cwd=None):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    return r.returncode, r.stdout + r.stderr


def expect(name, args, code, must=None, mustnot=None, cwd=None):
    rc, out = run(args, cwd)
    ok = rc == code and (must is None or re.search(must, out, re.M)) and (mustnot is None or not re.search(mustnot, out, re.M))
    results.append((name, bool(ok)))
    print("%s  %s" % ("PASS" if ok else "FAIL", name))
    if not ok:
        print("      exit %d (wanted %d)\n      %s" % (rc, code, out.strip().replace("\n", "\n      ")[-1200:]))
    return out


def ff(*a):
    rc, out = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + list(a))
    if rc:
        raise SystemExit("fixture failed: " + out[-400:])


def main():
    keep = "--keep" in sys.argv
    tmp = tempfile.mkdtemp(prefix="mp_preflight_")
    j = lambda n: os.path.join(tmp, n)
    enc = ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    try:
        # an animated logo like the reviewed one: black frame 0, a square that spins (moves) for 2 s, then holds, cream ground, a soundtrack
        ff("-f", "lavfi", "-i", "color=c=0xe2d0a9:s=270x480:d=4:r=30", "-f", "lavfi", "-i", "color=c=0xd4a017:s=80x80:d=4:r=30",
           "-f", "lavfi", "-i", "sine=f=330:d=4:sample_rate=48000",
           "-filter_complex", "[0][1]overlay=x='if(lt(t,2),20+80*t,180)':y=200,drawbox=enable='eq(n,0)':x=0:y=0:w=iw:h=ih:color=black:t=fill[v]",
           "-map", "[v]", "-map", "2:a", *enc, "-c:a", "aac", "-shortest", j("logo.mp4"))
        out = expect("asset_probe: blank frame 0, settle, no alpha, audio", [PY, os.path.join(S, "asset_probe.py"), j("logo.mp4"), "--out", j("probe")], 0,
                     r"frame 0 blank")
        for pat, name in ((r"settles\s+frame (5\d|6\d)\b", "asset_probe: settles near 2 s"), (r"WARN\s+no alpha", "asset_probe: says no alpha"),
                          (r"WARN\s+has a soundtrack", "asset_probe: says it has sound"), (r"sheet\s+.*sheet\.jpg", "asset_probe: writes a sheet")):
            ok = re.search(pat, out) is not None
            results.append((name, ok))
            print("%s  %s" % ("PASS" if ok else "FAIL", name))
        with open(j("recipes.md"), "w", encoding="utf-8") as f:
            f.write("| logo.mp4 | trimBefore 60, fade 12 f, Freeze 110 | ReelX |\n| other.mp4 | - | - |\n")
        expect("asset_probe: prints the approved recipe", [PY, os.path.join(S, "asset_probe.py"), j("logo.mp4"), "--out", j("probe"), "--recipes", j("recipes.md")], 0,
               r"RECIPE\s+\| logo\.mp4 \| trimBefore 60", r"other\.mp4")

        # code lint
        os.makedirs(j("src"))
        with open(j("src/Film.tsx"), "w", encoding="utf-8") as f:
            f.write('const A = () => <div style={{transform: `scaleX(${p})`}} />;\n'
                    'const M = () => <div style={{transform: "scaleX(-1)"}} />;\n'
                    'const B = () => <div style={{transform: `rotateX(${a}deg)`}} />; // lint-ok: the idea is a flip card\n'
                    'const C = () => <Sparkle at={3} />;\n'
                    'const T = () => <h1 style={{lineHeight: 1.04, fontSize: 140, overflow: "hidden"}}>ORGANIZAÇÃO</h1>;\n'
                    'const V = () => <OffthreadVideo src={staticFile("logo.mp4")} muted />;\n'
                    'const W = () => <OffthreadVideo src={staticFile("logo.mp4")} muted trimBefore={60} />;\n')
        L = lambda *x: [PY, os.path.join(S, "code_lint.py"), j("src")] + list(x)
        out = expect("code_lint: forbidden wipe and sparkle FAIL", L("--forbid", "wipe,sparkle"), 1, r"^FAIL wipe .*Film\.tsx:1\b")
        checks = ((r"^FAIL sparkle .*:4\b", "code_lint: <Sparkle/> is the sparkle family"),
                  (r"^FAIL line_height .*:5\b", "code_lint: line-height 1.04 with upper-case accents FAILS"),
                  (r"^WARN glyph_cut .*:5\b", "code_lint: overflow hidden by a 140 px title warns"),
                  (r"^WARN video_raw .*:6\b", "code_lint: video without trim warns"))
        for pat, name in checks:
            ok = re.search(pat, out, re.M) is not None
            results.append((name, ok))
            print("%s  %s" % ("PASS" if ok else "FAIL", name))
        for pat, name in ((r":2\b", "code_lint: a constant mirror scaleX(-1) is not a wipe"), (r"rotateX", "code_lint: lint-ok skips the line"),
                          (r"video_raw .*:7\b", "code_lint: trimBefore silences video_raw")):
            ok = re.search(pat, out, re.M) is None
            results.append((name, ok))
            print("%s  %s" % ("PASS" if ok else "FAIL", name))
        expect("code_lint: nothing forbidden -> only the layout FAIL", L(), 1, r"^WARN wipe", r"^FAIL wipe")

        # R8 / R9
        mover = "color=c=0x808080:s=270x480:d=3:r=30[bg];color=c=0xff8a00:s=60x60:d=3:r=30[b];[bg][b]overlay=x='40+50*t':y=200"
        ff("-filter_complex", mover + "[v]", "-map", "[v]", *enc, j("clean.mp4"))
        ff("-filter_complex", mover + ",drawbox=enable='eq(n,45)':x=0:y=0:w=iw:h=ih:color=black:t=fill[v]", "-map", "[v]", *enc, j("blip.mp4"))
        ff("-filter_complex", mover + ",drawbox=enable='eq(n,0)':x=0:y=0:w=iw:h=ih:color=black:t=fill[v]", "-map", "[v]", *enc, j("open.mp4"))
        R = lambda f, *x: [PY, os.path.join(S, "review.py"), j(f), "--zones", "none", "--out", j(f + "-rv")] + list(x)
        expect("R8: a clean mover has no blip", R("clean.mp4"), 0, r"^R8 .*PASS")
        expect("R8: one black frame mid-film FAILS", R("blip.mp4"), 1, r"^R8 .*FAIL.*1\.50 s")
        expect("R8: --blip-max 1 allows a designed one", R("blip.mp4", "--blip-max", "1"), 0, r"^R8 .*PASS")
        expect("R9: black frame 0 warns", R("open.mp4"), 0, r"^R9 .*WARN")
        expect("R9: --first-frame-required FAILS it", R("open.mp4", "--first-frame-required"), 1, r"^R9 .*FAIL")

        # contrato --lint runs the preflight
        c = json.loads(run([PY, os.path.join(S, "contrato.py"), "--init"])[1])
        c.update({"film": "clean.mp4", "source": ["src"], "assets": ["logo.mp4"], "recipes": "recipes.md", "manifest": None, "cues": None, "master_input": None})
        c["spans"][0].update({"from": 0.0, "to": 2.0})
        c["spans"][1].update({"from": 2.0, "to": 3.0, "crops": []})
        with open(j("contrato.json"), "w", encoding="utf-8") as f:
            json.dump(c, f)
        expect("contrato --lint: forbidden wipe in the code FAILS before any render", [PY, os.path.join(S, "contrato.py"), j("contrato.json"), "--lint"], 1,
               r"code\s+wipe\s+FAIL[\s\S]*asset\s+logo\.mp4\s+REVIEW .*RECIPE[\s\S]*RESULT FAIL \(preflight\)")
        with open(j("src/Film.tsx"), "w", encoding="utf-8") as f:
            f.write('const A = () => <div style={{opacity: o}} />;\n')
        expect("contrato --lint: clean code passes", [PY, os.path.join(S, "contrato.py"), j("contrato.json"), "--lint"], 0, r"RESULT PASS \(preflight\)")

        # pipeline: cache, stop, times
        with open(j("in.txt"), "w") as f:
            f.write("a")
        pipe = {"steps": [{"name": "one", "run": "%s -c \"open('o1.txt','w').write(open('in.txt').read())\"" % PY.replace("\\", "/"), "inputs": ["in.txt"], "outputs": ["o1.txt"]},
                          {"name": "look", "run": "%s -c \"print('stills')\"" % PY.replace("\\", "/"), "inputs": ["o1.txt"], "stop": True},
                          {"name": "two", "run": "%s -c \"open('o2.txt','w').write('b')\"" % PY.replace("\\", "/"), "inputs": ["o1.txt"], "outputs": ["o2.txt"]}]}
        with open(j("pipeline.json"), "w") as f:
            json.dump(pipe, f)
        P = [PY, os.path.join(S, "pipeline.py"), j("pipeline.json")]
        expect("pipeline: first run pauses at the stop step", P, 3, r"look\s+ran[\s\S]*\(paused\)")
        expect("pipeline: second run goes on, earlier steps cached", P, 0, r"one\s+cached[\s\S]*look\s+cached[\s\S]*two\s+ran")
        expect("pipeline: nothing changed -> all cached", P, 0, r"two\s+cached")
        with open(j("in.txt"), "w") as f:
            f.write("changed")
        expect("pipeline: a changed input reruns from that step", P, 3, r"one\s+ran")
        expect("pipeline: times are logged", [PY, "-c", "import json;print(len(open(r'%s').read().splitlines()))" % j("pipeline-times.jsonl")], 0, r"^4$")

        # mixvoice
        ff("-f", "lavfi", "-i", "sine=f=220:d=3:sample_rate=48000,volume=enable='lt(mod(t,1),0.6)':volume=1,volume=enable='gte(mod(t,1),0.6)':volume=0", j("voice.wav"))
        ff("-f", "lavfi", "-i", "anoisesrc=c=pink:d=2:r=48000:a=0.3", j("music.wav"))
        ff("-f", "lavfi", "-i", "sine=f=1200:d=0.5:sample_rate=48000", j("pop.wav"))
        with open(j("sfx.json"), "w") as f:
            json.dump([{"t": 0.2, "file": "pop.wav"}], f)
        expect("mixvoice: writes the reference mix", [PY, os.path.join(S, "mixvoice.py"), "--voice", j("voice.wav"), "--music", j("music.wav"), "--duration", "3",
                                                      "--out", j("mix.wav"), "--sfx", j("sfx.json")], 0, r"LU under\), 1 sfx")
        rc, d = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", j("mix.wav")])
        ok = rc == 0 and abs(float(d.strip() or 0) - 3.0) < 0.03
        results.append(("mixvoice: exactly the duration asked (%s s)" % d.strip(), ok))
        print("%s  mixvoice: exactly the duration asked (%s s)" % ("PASS" if ok else "FAIL", d.strip()))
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
