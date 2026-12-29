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

        # brand: site and colours
        for nm, code in (("site_ok", "a = 'https://sistemas.projectxsistem.com.br/'; mail = 'x@projectxsistem.com.br'"), ("site_bad", "a = 'WWW.ProjectXSistem.com.br'"),
                         ("color_ok", "c = '#ff8a00'"), ("color_bad", "c = '#FBBF24'"), ("color_rgb", "c = 'rgba(251, 191, 36, .5)'"), ("yellow", "c = '#FFD100'"),
                         ("label", "            PROJECT X DIREÇÃO"), ("label_note", "// Reel Project X Direção")):
            with open(j(nm + ".ts"), "w", encoding="utf-8") as f:
                f.write(code + "\n")
        B = lambda f, brand: [PY, os.path.join(S, "code_lint.py"), j(f + ".ts"), "--brand", brand]
        expect("brand: the site of Sistemas is not mistaken for the one it contains, nor is an e-mail", B("site_ok", "projectx-sistemas"), 0, r"0 findings")
        expect("brand: the site of Sistemas FAILS in a film of Direcao", B("site_ok", "projectx-direcao"), 1, r"^FAIL brand_site .*write projectxsistem\.com\.br")
        expect("brand: the site of Direcao FAILS in a film of Sistemas, any case, with www", B("site_bad", "projectx-sistemas"), 1, r"^FAIL brand_site")
        expect("brand: client work may sign with the site of Project X", B("site_bad", "outro"), 0, r"0 findings")
        expect("brand: #ff8a00 passes in Project X", B("color_ok", "projectx-sistemas"), 0, r"0 findings")
        expect("brand: #FBBF24 FAILS in Project X", B("color_bad", "projectx-sistemas"), 1, r"^FAIL brand_color .*#ff8a00")
        expect("brand: the same yellow as rgba FAILS too", B("color_rgb", "projectx-direcao"), 1, r"^FAIL brand_color")
        expect("brand: #fbbf24 is not checked in client work", B("color_bad", "outro"), 0, r"0 findings")
        expect("brand: Direcao signs only as Project X", B("label", "projectx-direcao"), 1, r"^FAIL brand_label")
        expect("brand: a comment may name the business", B("label_note", "projectx-direcao"), 0, r"0 findings")
        expect("brand: #FFD100 only warns in Brilho", B("yellow", "brilho"), 0, r"^WARN brand_color .*#FDC912")

        # R8 / R9
        mover = "color=c=0x808080:s=270x480:d=3:r=30[bg];color=c=0xff8a00:s=60x60:d=3:r=30[b];[bg][b]overlay=x='40+50*t':y=200"
        ff("-filter_complex", mover + "[v]", "-map", "[v]", *enc, j("clean.mp4"))
        ff("-filter_complex", mover + ",drawbox=enable='eq(n,45)':x=0:y=0:w=iw:h=ih:color=black:t=fill[v]", "-map", "[v]", *enc, j("blip.mp4"))
        ff("-filter_complex", mover + ",drawbox=enable='eq(n,0)':x=0:y=0:w=iw:h=ih:color=black:t=fill[v]", "-map", "[v]", *enc, j("open.mp4"))
        R = lambda f, *x: [PY, os.path.join(S, "review.py"), j(f), "--zones", "none", "--out", j(f + "-rv")] + list(x)
        ff("-filter_complex", "testsrc=s=270x480:d=3:r=30,fade=t=out:st=1.0:d=0.5:enable='lt(t,1.5)',fade=t=in:st=1.5:d=0.5:enable='gte(t,1.5)'[v]", "-map", "[v]", *enc, j("dip.mp4"))
        expect("R8: a clean mover has no blip", R("clean.mp4"), 0, r"^R8 .*PASS")
        ff("-f", "lavfi", "-i", "color=0x0B0D12:s=270x480:d=3:r=30", "-vf", "drawbox=x=60+20*t:y=200:w=110:h=14:color=0x6a7080:t=fill,drawbox=x=60:y=240:w=150:h=10:color=0x565c6a:t=fill,drawbox=color=black:t=fill:enable='eq(n,45)'", *enc, j("dark.mp4"))
        expect("R8: one black frame in a dark, discreet scene is a blip", R("dark.mp4"), 1, r"^R8 .*FAIL")
        expect("R8: an eased fade through black is not a blip", R("dip.mp4"), 0, r"^R8 .*PASS")
        expect("R8: one black frame mid-film FAILS", R("blip.mp4"), 1, r"^R8 .*FAIL.*1\.50 s")
        expect("R8: --blip-max 1 allows a designed one", R("blip.mp4", "--blip-max", "1"), 0, r"^R8 .*PASS")
        expect("R9: black frame 0 warns", R("open.mp4"), 0, r"^R9 .*WARN")
        expect("R9: --first-frame-required FAILS it", R("open.mp4", "--first-frame-required"), 1, r"^R9 .*FAIL")

        # contrato --lint runs the preflight
        c = json.loads(run([PY, os.path.join(S, "contrato.py"), "--init"])[1])
        c.update({"title": "logo film", "film": "clean.mp4", "source": ["src"], "assets": ["logo.mp4"], "recipes": "recipes.md", "manifest": None, "cues": None, "master_input": None})
        c.update({"brand": "projectx-sistemas", "cta": "Fale com a gente", "end_card": {"start": 0.2, "end": 2.9}})
        c["spans"][1]["contacts"] = ["(11) 96579-4905", "sistemas.projectxsistem.com.br"]
        c["spans"][0].update({"from": 0.0, "to": 2.0})
        c["spans"][1].update({"from": 2.0, "to": 3.0, "crops": []})
        with open(j("contrato.json"), "w", encoding="utf-8") as f:
            json.dump(c, f)
        expect("contrato --lint: forbidden wipe in the code FAILS before any render", [PY, os.path.join(S, "contrato.py"), j("contrato.json"), "--lint"], 1,
               r"code\s+wipe\s+FAIL[\s\S]*asset\s+logo\.mp4\s+REVIEW .*RECIPE[\s\S]*RESULT FAIL \(preflight\)")
        with open(j("src/Film.tsx"), "w", encoding="utf-8") as f:
            f.write('const A = () => <div style={{opacity: o}} />;\n')
        expect("contrato --lint: clean code passes", [PY, os.path.join(S, "contrato.py"), j("contrato.json"), "--lint"], 0, r"RESULT PASS \(preflight\)")

        # contrato --lint: what the contract must say (every case changes one thing in the contract that just passed)
        base = dict(c, assets=[], assets_none=True)
        spans = lambda *contacts: [c["spans"][0], dict(c["spans"][1], contacts=list(contacts))]

        def field(name, change, code, must, *flags):
            with open(j("field.json"), "w", encoding="utf-8") as f:
                json.dump(dict(base, **change), f)
            expect("contrato --lint: " + name, [PY, os.path.join(S, "contrato.py"), j("field.json"), "--lint", *flags], code, must)
        ok = r"RESULT PASS"
        field("assets_none says there is no reused file", {}, 0, ok)
        field("no assets and no assets_none FAILS", {"assets_none": False}, 1, r"assets\s+FAIL.*assets_none")
        field("no brand FAILS and lists the ids", {"brand": None}, 1, r"brand\s+FAIL.*projectx-direcao.*brilho, outro")
        field("an unknown brand FAILS", {"brand": "projectx"}, 1, r"brand\s+FAIL")
        field("an empty cta FAILS", {"cta": " "}, 1, r"cta\s+FAIL")
        field("an empty source FAILS", {"source": []}, 1, r"source\s+FAIL")
        field("a source that does not exist FAILS", {"source": ["nowhere"]}, 1, r"code_lint\s+FAIL.*not found")
        field("an asset that is not on disk FAILS", {"assets": ["ghost.mp4"]}, 1, r"ghost\.mp4\s+FAIL.*no such file")
        shutil.copy(j("logo.mp4"), j("clip2.mp4"))
        field("an asset with no recipe FAILS and shows how to declare a new use", {"assets": ["clip2.mp4"]}, 1, r"clip2\.mp4\s+FAIL.*new_use")
        field("a declared new use passes for review", {"assets": [{"path": "clip2.mp4", "new_use": "first film with it"}]}, 0, r"clip2\.mp4\s+REVIEW.*first film with it[\s\S]*" + ok)
        field("the site of another brand in contacts FAILS", {"spans": spans("projectxsistem.com.br")}, 1, r"contacts\s+FAIL.*projectxsistem\.com\.br is not the site of projectx-sistemas")
        field("the same contact is right for Direcao", {"brand": "projectx-direcao", "spans": spans("(11) 96579-4905", "projectxsistem.com.br")}, 0, ok)
        field("contacts without the site of the brand FAIL", {"spans": spans("(11) 96579-4905")}, 1, r"contacts\s+FAIL.*add it")
        field("client work needs no site of ours, and may sign with it", {"brand": "outro", "spans": spans("cliente.com.br", "projectxsistem.com.br")}, 0, ok)
        field("the site of another brand in the code FAILS", {"source": ["site_bad.ts"]}, 1, r"brand_site\s+FAIL")
        field("--final without the approved preview FAILS", {}, 1, r"preview_approved\s+FAIL", "--final")
        field("--final with it passes", {"preview_approved": "29/12: pode seguir"}, 0, ok, "--final")
        field("an end_card out of order is refused", {"end_card": {"start": 2, "end": 1}}, 2, r"end_card: write")
        field("an end_card past the end of the film is refused", {"end_card": {"start": 2, "end": 9}}, 2, r"end_card: ends at 9\.0 s")
        field("no end_card with contacts warns, does not fail", {"end_card": None}, 0, r"end_card.*missing: a span lists contacts")
        field("a cta longer than the end card can be read in warns", {"cta": "Comente a palavra direcao e receba o checklist"}, 0, r"cta\s+WARN.*characters / 15")

        ff("-f", "lavfi", "-i", "sine=f=220:d=1", "-c:a", "libmp3lame", j("mx_1001.mp3"))
        with open(j("fake.mp3"), "w") as f:
            f.write("not a sound")
        field("a music track in assets passes, with no recipe asked", {"assets": ["mx_1001.mp3"]}, 0, r"mx_1001\.mp3\s+PASS.*sound[\s\S]*" + ok)
        field("a sound file with no sound in it FAILS", {"assets": ["fake.mp3"]}, 1, r"fake\.mp3\s+FAIL.*no sound")
        site = "sistemas.projectxsistem.com.br"
        field("contacts without the phone of the brand FAIL", {"spans": spans(site)}, 1, r"contacts\s+FAIL.*96579-4905")
        field("the phone of another brand in contacts FAILS", {"spans": spans(site, "(11) 96579-4905", "(11) 94024-4769")}, 1, r"contacts\s+FAIL.*phone of brilho")
        field("the phone of another brand in the cta FAILS", {"cta": "Chame 5511940244769"}, 1, r"cta\s+FAIL.*phone of brilho")
        field("the phone passes with 55 and no punctuation", {"spans": spans(site, "wa.me/5511965794905")}, 0, ok)
        field("the phone of Brilho passes in Brilho", {"brand": "brilho", "spans": spans("(11) 94024-4769", "brilhodosmeusolhos.com.br")}, 0, ok)
        field("client work may carry any phone", {"brand": "outro", "spans": spans("(21) 3333-4444", "(11) 96579-4905")}, 0, ok)
        field("the template text left in contacts FAILS, client work too", {"brand": "outro", "spans": spans("phone as it must be written")}, 1, r"contacts\s+FAIL.*template")
        field("the template title FAILS", {"title": "short name of the film and the platform"}, 1, r"title\s+FAIL.*template")
        late = [c["spans"][0], dict(c["spans"][1], to=99.0)]
        field("a span past the end of the film is refused", {"spans": late}, 2, r"ends at 99\.0 s but the film lasts")
        field("before the render, a span past the pre-master film is refused", {"film": "later.mp4", "master_input": "clean.mp4", "spans": late}, 2, r"ends at 99\.0 s but the film lasts")
        field("before any render, a span far past the end_card is refused", {"film": "later.mp4", "spans": late}, 2, r"ends at 99\.0 s.*end_card")
        field("a span with the exit after the end_card passes", {"film": "later.mp4"}, 0, ok)
        for enc_ in ("utf-16", "utf-8-sig"):                  # what > and Out-File write in PowerShell 5
            with open(j("bom.json"), "w", encoding=enc_) as f:
                json.dump(base, f)
            expect("contrato --lint: reads a contract saved as " + enc_, [PY, os.path.join(S, "contrato.py"), j("bom.json"), "--lint"], 0, ok)

        # the audit hands end_card to review.py: a declared closing card may stand still
        ff("-filter_complex", mover.replace("d=3", "d=6").replace("50*t", "50*(min(t,1)+max(t-5,0))") + "[v]", "-map", "[v]", *enc, j("card.mp4"))
        for nm, card, code, must in (("undeclared still card FAILS no_dead_air", None, 1, r"no_dead_air\s+FAIL"), ("declared one passes", {"start": 1, "end": 5}, 0, r"no_dead_air\s+PASS")):
            with open(j("card.json"), "w", encoding="utf-16") as f:
                json.dump({"end_card": card, "global": ["no_dead_air"], "spans": [{"name": "all", "from": 0, "to": 6, "kind": "graphic"}]}, f)
            expect("contrato: " + nm, [PY, os.path.join(S, "contrato.py"), j("card.json"), j("card.mp4"), "--no-pack"], code, must)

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
