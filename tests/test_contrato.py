#!/usr/bin/env python3
"""test_contrato.py - offline tests of contrato.py (the requirements contract). Fixtures come from test_speech.py (synthetic, temp
folder, deleted). Needs numpy and ffmpeg; exit 0 = all passed.
Usage: python tests/test_contrato.py [--keep]
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

try:
    import numpy  # noqa: F401
except ImportError:
    print("SKIP  numpy not installed")
    sys.exit(0)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "scripts")
sys.path.insert(0, os.path.join(ROOT, "tests"))
import test_speech as ts  # noqa: E402

PY = sys.executable
results = []


def expect(name, args, code, must=None, mustnot=None):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = r.stdout + r.stderr
    ok = r.returncode == code and (must is None or re.search(must, out, re.M) is not None) and (mustnot is None or re.search(mustnot, out, re.M) is None)
    results.append((name, ok))
    print("%s  %s" % ("PASS" if ok else "FAIL", name))
    if not ok:
        print("      exit %d (wanted %d)\n      %s" % (r.returncode, code, out.strip().replace("\n", "\n      ")[-1200:]))


def check(name, ok):
    results.append((name, bool(ok)))
    print("%s  %s" % ("PASS" if ok else "FAIL", name))


def main():
    keep = "--keep" in sys.argv
    tmp = tempfile.mkdtemp(prefix="mp_contrato_")
    j = lambda n: os.path.join(tmp, n)
    try:
        ts.audio_fixtures(tmp)
        ts.video_fixtures(tmp)
        enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-t", "10"]
        for nm, wv in (("a_good", "mix_good.wav"), ("a_kick", "mix_kick.wav")):
            ts.ff("-stream_loop", "-1", "-i", j("clip.mp4"), "-i", j(wv), "-map", "0:v", "-map", "1:a", *enc, j(nm + ".mp4"))
        with open(j("pm_s.json"), "w", encoding="utf-8") as f:
            json.dump({"voice": "voice.wav", "voice_start": 0.0, "words": "words.json"}, f)
        speech = {"name": "fala", "from": 0.5, "to": 5.5, "kind": "speech", "forbid": ["wipe", "strip", "impact"], "allow": ["badge"],
                  "require": ["source_whole", "entrance_clean", "no_repeat", "voice_original"]}
        cta = {"name": "cta", "from": 5.5, "to": 6.0, "kind": "graphic", "require": ["icons_whole", "contacts_present"], "contacts": ["(00) 00000-0000"],
               "crops": [{"name": "icons", "bbox": [0.1, 0.8, 0.8, 0.1], "t": 5.7}]}
        with open(j("film.tsx"), "w", encoding="utf-8") as f:
            f.write("export const A = () => null;\n")
        contract = {"title": "test", "brand": "outro", "cta": "call us", "source": ["film.tsx"], "assets_none": True, "manifest": "pm.json", "cues": "cues_clean.json", "spans": [speech, cta]}
        with open(j("c.json"), "w", encoding="utf-8") as f:
            json.dump(contract, f)
        with open(j("cues_clean.json"), "w", encoding="utf-8") as f:
            json.dump({"visual": [{"t": 2.0, "dur": 1.0, "kind": "badge", "bbox": [0.1, 0.8, 0.8, 0.1]}], "sfx": [{"t": 4.0, "kind": "pop"}]}, f)
        with open(j("cues_wipe.json"), "w", encoding="utf-8") as f:
            json.dump({"visual": [{"t": 3.0, "dur": 0.5, "kind": "wipe-in"}], "camera": [{"t": 1.0, "dur": 1.0, "kind": "whoosh-pan"}], "sfx": [{"t": 4.0, "kind": "impact-hero"}, {"t": 4.5, "kind": "mystery"}]}, f)
        with open(j("c_wipe.json"), "w", encoding="utf-8") as f:
            json.dump(dict(contract, cues="cues_wipe.json"), f)
        C = lambda c, film, *a: [PY, os.path.join(S, "contrato.py"), j(c), j(film), "--out", j("o_" + c + film)] + list(a)

        expect("contrato: a valid contract lints", [PY, os.path.join(S, "contrato.py"), j("c.json"), "--lint"], 0, r"contract ok: 2 spans")
        with open(j("c_bad.json"), "w", encoding="utf-8") as f:
            json.dump({"spans": [{"name": "x", "from": 5, "to": 2, "forbid": ["wipee"], "require": ["loudness"]}], "global": ["voice_original"]}, f)
        expect("contrato: an invalid contract is refused with every reason", [PY, os.path.join(S, "contrato.py"), j("c_bad.json"), "--lint"], 2, r"from/to[\s\S]*not a family[\s\S]*whole film[\s\S]*belongs to a span")
        expect("contrato: --init prints a contract", [PY, os.path.join(S, "contrato.py"), "--init"], 0, r'"spans"')
        expect("contrato: --list-rules names the gate behind each rule", [PY, os.path.join(S, "contrato.py"), "--list-rules"], 0, r"music_constant .*S1-S3")
        init = subprocess.run([PY, os.path.join(S, "contrato.py"), "--init"], capture_output=True, text=True).stdout
        with open(j("c_init.json"), "w", encoding="utf-8") as f:
            f.write(init)
        expect("contrato: the template not filled in is refused, field by field", [PY, os.path.join(S, "contrato.py"), j("c_init.json"), "--lint", "--final"], 1,
               r"brand\s+FAIL[\s\S]*cta\s+FAIL[\s\S]*source\s+FAIL[\s\S]*assets\s+FAIL[\s\S]*preview_approved\s+FAIL[\s\S]*RESULT FAIL")

        expect("contrato: a clean film holds the picture rules; the voice rule is not measured, never passed", C("c.json", "v_clean.mp4", "--manifest", j("pm.json")), 0,
               r"forbid\s+wipe\s+PASS[\s\S]*source_whole\s+PASS[\s\S]*voice_original\s+NOT MEASURED[\s\S]*picture_untouched\s+PASS[\s\S]*cta\s+review\s+icons_whole\s+REVIEW[\s\S]*^RESULT PASS", r"^ERROR")
        expect("contrato: --strict fails what could not be measured", C("c.json", "v_clean.mp4", "--manifest", j("pm.json"), "--strict"), 1, r"^RESULT FAIL")
        expect("contrato: a declared wipe and an impact inside the speech each fail their own family, a layer in no family is listed for review", C("c_wipe.json", "v_clean.mp4", "--manifest", j("pm.json")), 1,
               r"classify 'mystery'\s+REVIEW[\s\S]*forbid\s+wipe\s+FAIL.*wipe-in[\s\S]*forbid\s+impact\s+FAIL.*impact-hero", r"forbid\s+strip\s+FAIL")
        expect("contrato: a light band measured in the picture fails the rule it belongs to", C("c.json", "v_band.mp4", "--manifest", j("pm.json")), 1, r"(picture_untouched|no_loose_graphics|entrance_clean)\s+FAIL")
        expect("contrato: footage that repeats fails no_repeat", C("c.json", "v_repeat.mp4", "--manifest", j("pm_rep.json")), 1, r"no_repeat\s+FAIL")
        with open(j("c_nom.json"), "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in contract.items() if k != "manifest"}, f)
        expect("contrato: without a manifest nothing is passed that was not measured", C("c_nom.json", "v_clean.mp4"), 0, r"source_whole\s+NOT MEASURED[\s\S]*^RESULT PASS")
        click = {"name": "fala", "from": 0.5, "to": 9.5, "kind": "speech", "require": ["no_clicks", "voice_original"]}
        for nm, mi in (("c_pre.json", "a_kick.mp4"), ("c_nopre.json", None)):
            with open(j(nm), "w", encoding="utf-8") as f:
                json.dump(dict({"title": "t", "manifest": "pm_s.json", "spans": [click]}, **({"master_input": mi} if mi else {})), f)
        expect("contrato: without master_input the sound gates read the film", C("c_nopre.json", "a_good.mp4"), 0, r"no_clicks\s+PASS", r"read master_input")
        expect("contrato: the sound gates read master_input, the film before mastering, when it is given", C("c_pre.json", "a_good.mp4"), 1, r"no_clicks\s+FAIL.*read master_input")
        o = j("o_c.jsonv_clean.mp4")
        check("contrato: report, review list and pack are written", all(os.path.isfile(os.path.join(o, p)) for p in ("contrato.json", "contrato.md", "REVISAO.md", "pack/REVIEW.md", "pack/crops/icons.png", "pack/entries/badge_2.0.png")))
        rv = open(os.path.join(o, "REVISAO.md"), encoding="utf-8").read()
        check("contrato: the review list names the contacts and the files to open", "(00) 00000-0000" in rv and "crops/icons.png" in rv)
        rep = json.load(open(os.path.join(o, "contrato.json"), encoding="utf-8"))
        check("contrato: the layers active in the span are listed with their verdict", any(x["kind"] == "badge" and x["verdict"] == "allowed" for x in rep["layers"]))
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
