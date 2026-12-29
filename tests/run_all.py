#!/usr/bin/env python3
"""run_all.py - offline test suite. Builds video fixtures with ffmpeg (lavfi, no fonts, no network) in a temp folder,
runs every script on them and on tests/fixtures/*.html, checks exit codes and key lines, then deletes the temp folder.

Usage: python tests/run_all.py [--keep] [--skip-browser]
Browser tests are skipped (not failed) when no Chrome or Edge is found. Exit 0 = all passed.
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
FX = os.path.join(ROOT, "tests", "fixtures")
PY = sys.executable
results = []


def sh(args, cwd=None):
    r = subprocess.run(args, capture_output=True, text=True, cwd=cwd, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout + r.stderr


def expect(name, args, code, must=None, cwd=None):
    rc, out = sh(args, cwd)
    ok = rc == code and (must is None or re.search(must, out, re.M) is not None)
    results.append((name, ok))
    print("%s  %s" % ("PASS" if ok else "FAIL", name))
    if not ok:
        print("      exit %d (wanted %d)%s\n      %s" % (rc, code, "" if must is None else ", wanted /%s/" % must, out.strip().replace("\n", "\n      ")[-1500:]))
    return out


def ff(*args):
    rc, out = sh(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + list(args))
    if rc:
        raise SystemExit("fixture build failed: " + out[-500:])


def build(tmp):
    s = "540x960"
    j = lambda n: os.path.join(tmp, n)
    enc = ["-c:v", "libx264", "-pix_fmt", "yuv420p"]

    def mover(name, dur, x, y="420+40*cos(t*2)", post="", audio=None, color="0xff8a00"):
        """A 140 px square moving on a dark ground (overlay evaluates x/y per frame), optional extra filters and a sine soundtrack."""
        g = ("color=c=0x101828:s=%s:d=%s:r=30[bg];color=c=%s:s=140x140:r=30:d=%s[b];[bg][b]overlay=x='%s':y='%s':shortest=1%s[v]"
             % (s, dur, color, dur, x, y, ("," + post) if post else ""))
        args = ["-filter_complex", g, "-map", "[v]"]
        if audio:
            args = ["-f", "lavfi", "-i", "sine=f=%d:d=%s:sample_rate=48000" % (audio[0], dur)] + args + ["-map", "0:a", "-af", audio[1], "-c:a", "aac"]
        ff(*(args + enc + [j(name)]))

    wave = "200+60*sin(t*3)"
    mover("good-raw.mp4", 4, wave, audio=(220, "volume=-6dB"))
    mover("silent.mp4", 4, wave)
    mover("hold.mp4", 4, "if(lt(t,1),100+300*t,400)", y="420")                                   # moves 1 s, then sits 3 s
    mover("freeze.mp4", 5, "if(lt(t,1),100+200*t,if(lt(t,3.6),300,300+200*(t-3.6)))", y="420")    # frozen 1-3.6 s
    marks = ",".join("drawbox=x=%d:y=40:w=5:h=34:color=white:t=fill" % (60 + 13 * k) for k in range(30))
    mover("edge.mp4", 4, wave, post=marks)                                                        # text-like marks in the top margin
    mover("loud.mp4", 4, wave, audio=(440, "volume=12dB,alimiter=limit=1:level=false"))
    # dense soundtrack: quiet pink noise under sparse hard clicks (-2 dBFS peaks), so loudnorm has to boost it and the peaks overshoot
    ff("-f", "lavfi", "-i", "testsrc=s=320x240:d=5:r=30", "-f", "lavfi", "-i", "anoisesrc=c=pink:d=5:r=48000:a=0.1",
       "-f", "lavfi", "-i", "aevalsrc='if(lt(mod(t,0.4),0.002),0.8,0)':s=48000:d=5", "-filter_complex", "[1][2]amix=inputs=2:normalize=0[a]",
       "-map", "0:v", "-map", "[a]", *enc, "-c:a", "aac", "-b:a", "256k", j("dense.mp4"))
    ff("-f", "lavfi", "-i", "color=c=black:s=%s:d=3:r=30" % s, *enc, j("black.mp4"))
    # full-frame black/white alternation at 5 Hz (10 transitions per second)
    ff("-f", "lavfi", "-i", "color=c=black:s=%s:d=3:r=30,geq=lum='if(lt(mod(N\\,6)\\,3)\\,16\\,235)':cb=128:cr=128" % s, *enc, j("flash.mp4"))
    # six squares in six separate cells, all moving: a crowd of foci for emphasis.py
    cells = [(135, 160), (405, 160), (135, 480), (405, 480), (135, 800), (405, 800)]
    parts = ["color=c=0x101828:s=%s:d=4:r=30[v0]" % s]
    for k, (cx, cy) in enumerate(cells, 1):
        parts.append("color=c=0xff8a00:s=70x70:r=30:d=4[q%d]" % k)
    for k, (cx, cy) in enumerate(cells, 1):
        parts.append("[v%d][q%d]overlay=x='%d+50*sin(t*3+%d)':y='%d+50*cos(t*2+%d)':shortest=1[v%d]" % (k - 1, k, cx, k, cy, k, k))
    ff("-filter_complex", ";".join(parts), "-map", "[v%d]" % len(cells), *enc, j("busy.mp4"))
    # voice-like tone bursts (0-2 s of every 4 s) and a pink-noise bed, 10 s, for duck.py
    ff("-f", "lavfi", "-i", "aevalsrc='0.5*sin(2*PI*220*t)*(lt(mod(t,4),2))':s=48000:d=10", j("voice.wav"))
    ff("-f", "lavfi", "-i", "anoisesrc=c=pink:a=0.25:r=48000:d=10", j("bed.wav"))
    return j


STYLE = {"W3": "kicker.html", "W4": "slide.html", "W5": "typing.html", "W6": "progress.html", "W7": "card.html"}


def style_tests(P):
    """W3-W7: each fixture raises its own style warning and none of the others; opt-outs, --skip and --strict-style."""
    def statuses(f, *a):
        rc, out = sh(P(f, "--json", *a))
        try:
            return rc, {r["id"]: r["status"] for r in json.loads(out[out.index("{"):])["rules"]}
        except ValueError:
            return rc, {}

    def check(name, ok):
        results.append((name, ok))
        print("%s  %s" % ("PASS" if ok else "FAIL", name))

    for rule, f in STYLE.items():
        rc, st = statuses(f)
        check("probe: %s warns %s only (exit 0)" % (f, rule),
              rc == 0 and st.get(rule) == "WARN" and all(st.get(k) == "PASS" for k in STYLE if k != rule))
    for f in ("good.html", "allowed.html"):
        rc, st = statuses(f)
        check("probe: %s raises no style warning" % f, rc == 0 and bool(st) and all(st.get(k) == "PASS" for k in STYLE))
    rc, st = statuses("kicker.html", "--strict-style")
    check("probe: --strict-style turns W3 into FAIL (exit 1)", rc == 1 and st.get("W3") == "FAIL")
    rc, st = statuses("card.html", "--strict-style", "--skip", "W7,W4")
    check("probe: --skip turns W7 off even with --strict-style", rc == 0 and st.get("W7") == "SKIP" and st.get("W4") == "SKIP")
    expect("probe: --skip refuses FAIL rules", P("good.html", "--skip", "L1"), 2, r"--skip takes warning rules")


def main():
    keep = "--keep" in sys.argv
    tmp = tempfile.mkdtemp(prefix="motionproof-test-")
    try:
        j = build(tmp)
        rv = lambda f, *extra: [PY, os.path.join(S, "review.py"), j(f), "--out", j(f + "-r")] + list(extra)
        expect("review: black film fails R1", rv("black.mp4"), 1, r"^R1 render\s+FAIL")
        expect("review: long end hold fails R3", rv("hold.mp4"), 1, r"^R3 ending\s+FAIL")
        expect("review: mid-film freeze fails R2", rv("freeze.mp4"), 1, r"^R2 dead air\s+FAIL.*frozen")
        for name, card in (("card", {"start": 1, "end": 3.7}), ("late", {"start": 3.4, "end": 3.7}), ("bad", {"start": 3})):
            with open(j(name + ".json"), "w", encoding="utf-8") as f:
                json.dump({"end_card": card}, f)
        expect("review: the contract's end card may stand still", rv("freeze.mp4", "--contrato", j("card.json")), 0, r"^R2 dead air\s+PASS.*end card 1\.00-3\.70")
        with open(j("card16.json"), "w", encoding="utf-16") as f:
            json.dump({"end_card": {"start": 1, "end": 3.7}}, f)
        expect("review: a contract in UTF-16 (PowerShell 5) is read", rv("freeze.mp4", "--contrato", j("card16.json")), 0, r"^R2 dead air\s+PASS.*end card 1\.00-3\.70")
        expect("review: a freeze outside the end card still fails R2", rv("freeze.mp4", "--contrato", j("late.json")), 1, r"^R2 dead air\s+FAIL.*frozen \S+-3\.40 s")
        expect("review: the end card does not excuse R3", rv("hold.mp4", "--contrato", j("card.json")), 1, r"^R3 ending\s+FAIL")
        expect("review: a broken end_card is refused", rv("freeze.mp4", "--contrato", j("bad.json")), 2, r"cannot read end_card")
        expect("review: 5 Hz flashing fails R4", rv("flash.mp4"), 1, r"^R4 flashes\s+FAIL")
        expect("review: marks in top margin warn R5", rv("edge.mp4"), 0, r"^R5 safe zones \(reels\)\s+WARN.*top")
        expect("review: --strict-zones turns R5 into FAIL", rv("edge.mp4", "--strict-zones"), 1, r"^R5 .*FAIL")
        expect("review: clean mover passes", rv("silent.mp4", "--expect", "4", "--exit-required"), 0, r"^RESULT PASS")
        expect("review: wrong --expect fails R1", rv("silent.mp4", "--expect", "5"), 1, r"duration .* expected")
        expect("review: --expect-audio without sound fails", rv("silent.mp4", "--expect-audio"), 1, r"^R6 sound\s+FAIL")
        expect("review: loud soundtrack fails R6", rv("loud.mp4"), 1, r"^R6 sound \(reels\)\s+FAIL")
        expect("review: unfaded soundtrack fails --fade-required", rv("good-raw.mp4", "--fade-required"), 1, r"no fade-out")
        expect("master: normalise and fade", [PY, os.path.join(S, "master.py"), j("good-raw.mp4"), j("good.mp4"), "--target", "reels"], 0, r"out -1[3-5]\.\d LUFS")
        expect("master: --dynamic-ok keeps loudnorm's dynamic fallback", [PY, os.path.join(S, "master.py"), j("dense.mp4"), j("dense-d.mp4"), "--target", "reels", "--dynamic-ok"], 0, r"dynamic \(--dynamic-ok\)")
        out = expect("master: dense track gets under the true-peak target", [PY, os.path.join(S, "master.py"), j("dense.mp4"), j("dense-m.mp4"), "--target", "reels"], 0, r"true peak -?[\d.]+ dBTP")
        m = re.search(r"true peak (-?[\d.]+) dBTP", out)
        rc, dd = sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", j("dense-m.mp4")])
        okd = bool(m) and rc == 0 and float(m.group(1)) <= -2.0 + 0.2 and abs(float(dd.split()[0]) - 5.0) < 0.1
        results.append(("master: dense TP <= target+0.2 and duration 5 s", okd))
        print("%s  master: dense TP %s, duration %s" % ("PASS" if okd else "FAIL", m.group(1) if m else "?", dd.strip()))
        expect("review: mastered film passes R6 with fade", rv("good.mp4", "--expect-audio", "--fade-required", "--expect", "4"), 0, r"^R6 sound \(reels\)\s+PASS")
        prof = j("profile.json")
        with open(prof, "w", encoding="utf-8") as f:
            json.dump({"exit_required": True, "fade_required": True, "expect_audio": True}, f)
        expect("review: profile applies defaults", rv("silent.mp4", "--profile", prof), 1, r"^R6 sound\s+FAIL")
        rep = json.load(open(j("good.mp4-r") + os.sep + "report.json", encoding="utf-8"))
        ok = rep["result"] == "PASS" and os.path.isfile(rep["sheet"])
        results.append(("review: report.json and sheet.jpg written", ok)); print("%s  review: report.json and sheet.jpg written" % ("PASS" if ok else "FAIL"))

        expect("beats: grid", [PY, os.path.join(S, "beats.py"), "grid", "--bpm", "120", "--fps", "30", "--duration", "2"], 0, r"beat\s+4\s+2\.000 s\s+frame\s+60")
        expect("beats: check", [PY, os.path.join(S, "beats.py"), "check", "--bpm", "120", "--fps", "30", "--cuts", "1.0,1.27"], 0, r"1 of 2 cuts")
        expect("beats: detect needs --audio", [PY, os.path.join(S, "beats.py"), "detect"], 2, r"needs --audio")

        E = lambda f, *a: [PY, os.path.join(S, "emphasis.py"), j(f)] + list(a)
        expect("emphasis: one mover passes E1", E("silent.mp4"), 0, r"^E1 emphasis budget\s+PASS")
        expect("emphasis: six movers warn E1 (exit 0)", E("busy.mp4"), 0, r"^E1 emphasis budget\s+WARN")
        expect("emphasis: --strict turns the warning into FAIL", E("busy.mp4", "--strict"), 1, r"^E1 emphasis budget\s+FAIL")
        expect("emphasis: higher --limit accepts the crowd", E("busy.mp4", "--limit", "8", "--strict"), 0, r"^E1 emphasis budget\s+PASS")

        B = lambda *a: [PY, os.path.join(S, "blind.py")] + list(a)
        ab = j("ab")
        out = expect("blind: prepare writes left, right, page and an outside key", B("prepare", j("good-raw.mp4"), j("silent.mp4"), "--out", ab, "--seed", "3"), 0, r"blind pair ready")
        okb = all(os.path.isfile(os.path.join(ab, f)) for f in ("left.mp4", "right.mp4", "compare.html")) and os.path.isfile(ab + ".key.json") and not os.path.exists(os.path.join(ab, "key.json"))
        rc, tags = sh(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", os.path.join(ab, "left.mp4")])
        okb = okb and "encoder" not in tags.lower() and "good-raw" not in tags and "silent" not in tags
        results.append(("blind: folder has no key and the copies carry no tags", okb)); print("%s  blind: folder has no key and the copies carry no tags" % ("PASS" if okb else "FAIL"))
        key = json.load(open(ab + ".key.json", encoding="utf-8"))
        expect("blind: reveal names the picked original", B("reveal", ab, "--pick", "left"), 0, r"picked left: .*%s" % re.escape(os.path.basename(key["left"])))
        sides = set()
        for sd in range(1, 9):
            d = j("ab%d" % sd)
            sh(B("prepare", j("good-raw.mp4"), j("silent.mp4"), "--out", d, "--seed", str(sd)))
            sides.add(json.load(open(d + ".key.json", encoding="utf-8"))["left"])
        results.append(("blind: seeds give both orders", len(sides) == 2)); print("%s  blind: seeds give both orders" % ("PASS" if len(sides) == 2 else "FAIL"))
        expect("blind: refuses a folder that is not empty", B("prepare", j("good-raw.mp4"), j("silent.mp4"), "--out", ab), 2, r"not empty")

        DK = lambda *a: [PY, os.path.join(S, "duck.py")] + list(a)
        expect("duck: mix writes the mix and the ducked bed", DK("mix", "--voice", j("voice.wav"), "--music", j("bed.wav"), "--out", j("duck-mix.wav"), "--ducked-out", j("bed-ducked.wav")), 0, r"music -12 dB under the voice")
        expect("duck: check passes on the ducked bed", DK("check", "--voice", j("voice.wav"), "--music", j("bed.wav"), "--ducked", j("bed-ducked.wav")), 0, r"D1 depth\s+PASS[\s\S]*D2 margin\s+PASS[\s\S]*D3 pumping\s+PASS")
        expect("duck: check fails on the music without ducking", DK("check", "--voice", j("voice.wav"), "--music", j("bed.wav"), "--ducked", j("bed.wav")), 1, r"D1 depth\s+FAIL")

        # the default mix, 22 LU under the voice and ending on the bed alone, has to pass R6 once mastered
        for gap, extra, code in (("22", [], 0), ("26", [], 0), ("22", ["--fade", "3"], 1)):
            label = "gap %s, %s" % (gap, "fade 3 s asked for" if extra else "default fade")
            expect("mixvoice: writes the film before mastering (%s)" % label, [PY, os.path.join(S, "mixvoice.py"), "--voice", j("voice.wav"), "--music", j("bed.wav"), "--duration", "4", "--gap", gap,
                    "--out", j("mv.wav"), "--video", j("silent.mp4"), "--mux", j("mv-pre.mp4")] + extra, 0, r"fade 3\.00 s" if extra else r"fade 0\.\d+ s")
            sh([PY, os.path.join(S, "master.py"), j("mv-pre.mp4"), j("mv.mp4"), "--target", "reels", "--no-fade"])
            expect("mixvoice: R6 %s (%s)" % ("fails" if code else "passes", label), rv("mv.mp4", "--expect-audio", "--fade-required"), code, r"^R6 sound \(reels\)\s+FAIL.*silent tail" if code else r"^R6 sound \(reels\)\s+PASS")

        # pipeline: no final render without a reviewed draft and the approval
        step = lambda name, code, **k: dict({"name": name, "run": '"%s" -c "%s"' % (PY.replace("\\", "/"), code)}, **k)
        def pipe(name, *steps):
            with open(j(name), "w", encoding="utf-8") as f:
                json.dump({"steps": list(steps)}, f)
            return [PY, os.path.join(S, "pipeline.py"), j(name)]
        draft, asked, final = step("draft-review", "print('review.py')"), step("approval", "import sys; sys.exit(1) # contrato.py --lint --final"), step("render", "open('final.txt','w')", outputs=["final.txt"])
        expect("pipeline: a final render without its gates is refused", pipe("p1.json", draft, final), 2, r"contrato\.py --lint --final")
        p2 = pipe("p2.json", draft, asked, final)
        expect("pipeline: a failed approval stops before the final render", p2, 1, r"approval\s+FAILED")
        expect("pipeline: --only render does not go round the gates", p2 + ["--only", "render"], 1, r"render\s+REFUSED")
        results.append(("pipeline: the final render never ran", not os.path.exists(j("final.txt")))); print("%s  pipeline: the final render never ran" % ("FAIL" if os.path.exists(j("final.txt")) else "PASS"))
        expect("pipeline: gates passed, the final render runs", pipe("p3.json", draft, step("approval", "print('contrato.py --lint --final')"), final), 0, r"render\s+ran")
        for kind in ("remotion", "html"):
            rc, out = sh([PY, os.path.join(S, "pipeline.py"), "--init", kind])
            expect("pipeline: --init %s has the draft and its gates" % kind, pipe("init-%s.json" % kind, *json.loads(out)["steps"]) + ["--dry"], 0, r"preview\s[\s\S]*approval\s[\s\S]*draft-review\s[\s\S]*render\s")

        led = j("ledger.jsonl")
        L = lambda *a: [PY, os.path.join(S, "ledger.py"), a[0], "--ledger", led] + list(a[1:])
        expect("ledger: first film accepted", L("add", "--brand", "acme", "--film", "f1", "--concept", "countdown", "--track", "t1", "--exit", "iris-on-logo", "--transition", "match-cut"), 0, r"recorded f1")
        expect("ledger: same track rejected", L("check", "--brand", "acme", "--concept", "map-or-plan", "--track", "t1", "--exit", "curtain"), 1, r"track 't1'")
        expect("ledger: same concept as last rejected", L("check", "--brand", "acme", "--concept", "Countdown ", "--track", "t2"), 1, r"concept")
        expect("ledger: half the axes repeat rejected", L("check", "--brand", "acme", "--concept", "map-or-plan", "--track", "t9", "--exit", "iris-on-logo", "--transition", "match-cut"), 1, r"50% of the axes")
        expect("ledger: new combination accepted", L("add", "--brand", "acme", "--film", "f2", "--concept", "map-or-plan", "--track", "t2", "--exit", "curtain", "--transition", "whip-pan"), 0, r"recorded f2")
        expect("ledger: other brand is independent", L("check", "--brand", "other", "--concept", "countdown", "--track", "t1"), 0, r"^NO HISTORY: no film of brand 'other'.*acme")
        expect("ledger: verdict", L("verdict", "--film", "f2", "--verdict", "rejected", "--note", "too busy"), 0, r"rejected")
        expect("ledger: rejected combo blocked for any brand", L("check", "--brand", "other", "--concept", "map-or-plan", "--exit", "curtain"), 1, r"rejected film f2")
        expect("ledger: a value outside the vocabulary is refused", L("add", "--brand", "acme", "--film", "f3", "--concept", "countdown", "--track", "t3", "--exit", "fade-0.5s"), 2, r"--exit 'fade-0\.5s' is not in[\s\S]*Accepted: .*curtain")
        expect("ledger: films without a verdict are named", L("check", "--brand", "acme", "--concept", "ui-documentary", "--track", "t8"), 0, r"1 film\(s\) of acme without a verdict.*f1")
        old = j("old.jsonl")
        with open(old, "w", encoding="utf-8") as f:
            f.write('{"brand": "b", "film": "o1", "concept": "countdown: relogio da feira", "exit": "some-devagar", "track": "mx_196-lojas"}\n')
        O = lambda *a: [PY, os.path.join(S, "ledger.py"), "check", "--ledger", old, "--brand", "b"] + list(a)
        expect("ledger: an old free-text line is never 'nothing repeats'", O("--concept", "map-or-plan", "--exit", "curtain"), 0, r"BY HAND .*o1: exit 'some-devagar'[\s\S]*^NOT PROVEN")
        for i, (was, now) in enumerate((("sistemas", "projectx-sistemas"), ("Direcao", "ProjectX-Direcao"))):
            with open(j("brand%d.jsonl" % i), "w", encoding="utf-8") as f:
                f.write(json.dumps({"brand": was, "film": "old", "concept": "countdown", "track": "t1"}) + "\n")
            expect("ledger: %s finds the old lines of %s" % (now, was), [PY, os.path.join(S, "ledger.py"), "check", "--ledger", j("brand%d.jsonl" % i), "--brand", now, "--concept", "countdown", "--track", "t2"], 1, r"repeats the last film \(old\)")
        expect("ledger: 'label: detail' counts as the label", O("--concept", "countdown", "--exit", "curtain"), 1, r"concept 'countdown' repeats")
        expect("ledger: a track is compared by its id", O("--concept", "map-or-plan", "--track", "mx_196"), 1, r"track 'mx_196'")
        expect("ledger: suggest", L("suggest", "--brand", "acme"), 0, r"free: .*single-held-shot")

        tokens = json.load(open(os.path.join(ROOT, "data", "tokens.json"), encoding="utf-8"))["curves"]
        zones = json.load(open(os.path.join(ROOT, "data", "zones.json"), encoding="utf-8"))
        kit = open(os.path.join(ROOT, "templates", "kit.js"), encoding="utf-8").read()
        ts = open(os.path.join(ROOT, "adapters", "remotion", "motionproof.ts"), encoding="utf-8").read()
        num = lambda v: [float(x) for x in v]
        drift = []
        for k, v in tokens.items():
            m = re.search(r"\b%s: \[([^\]]+)\]" % k, kit)
            if not m or num(m.group(1).split(",")) != num(v["bezier"]):
                drift.append("kit.js " + k)
            m = re.search(r"\b%s: \{ bezier: \[([^\]]+)\], frames: (\d+)" % k, ts)
            if not m or num(m.group(1).split(",")) != num(v["bezier"]) or int(m.group(2)) != v["frames"]:
                drift.append("motionproof.ts " + k)
        for k, v in zones.items():
            if k.startswith("_"):
                continue
            m = re.search(r"\b%s: \{ top: ([\d.]+), bottom: ([\d.]+), left: ([\d.]+), right: ([\d.]+) \}" % k, ts)
            if not m or num(m.groups()) != num([v["top"], v["bottom"], v["left"], v["right"]]):
                drift.append("motionproof.ts zone " + k)
        results.append(("tokens: kit.js and Remotion adapter match data/", not drift))
        print("%s  tokens: kit.js and Remotion adapter match data/%s" % ("PASS" if not drift else "FAIL", "" if not drift else " " + ", ".join(drift)))
        expect("remotion adapter runs under node", ["node", "-e", "import('./adapters/remotion/motionproof.ts').then(m=>{const b=m.safeBox('reels',1080,1920);if(b.left!==130||m.minFontPx(1080,1920)!==34||Math.abs(m.ease('linear')(0.5)-0.5)>1e-4)process.exit(1);console.log('ok')})"], 0, r"ok", cwd=ROOT)

        expect("speech, picture, frames, plan and proof gates (tests/test_speech.py)", [PY, os.path.join(ROOT, "tests", "test_speech.py")], 0, r"\d+ passed, 0 failed|SKIP")
        expect("master fixed-gain fallback and G1 uniform gain (tests/test_master.py)", [PY, os.path.join(ROOT, "tests", "test_master.py")], 0, r"\d+ passed, 0 failed|SKIP")
        expect("requirements contract (tests/test_contrato.py)", [PY, os.path.join(ROOT, "tests", "test_contrato.py")], 0, r"\d+ passed, 0 failed|SKIP")
        expect("preflight: asset probe, code lint, R8/R9, pipeline, mixvoice (tests/test_preflight.py)", [PY, os.path.join(ROOT, "tests", "test_preflight.py")], 0, r"\d+ passed, 0 failed")
        expect("doctor runs", ["node", os.path.join(S, "doctor.mjs"), "--min-free", "0"], 0, r"READY")
        rc, out = sh(["node", "-e", "import('./scripts/cdp.mjs').then(m=>console.log(m.findBrowser()||''))"], cwd=ROOT)
        if "--skip-browser" in sys.argv or not out.strip():
            print("SKIP  browser tests (%s)" % ("--skip-browser" if "--skip-browser" in sys.argv else "no Chrome or Edge found"))
        else:
            P = lambda f, *a: ["node", os.path.join(S, "probe.mjs"), os.path.join(FX, f), "--samples", "4"] + list(a)
            expect("probe: good text passes", P("good.html"), 0, r"GATE probe: PASS")
            expect("probe: small text fails L1", P("small.html"), 1, r"^L1 .*FAIL")
            expect("probe: low contrast fails L2", P("contrast.html"), 1, r"^L2 .*FAIL")
            expect("probe: text under platform UI fails L3", P("unsafe.html"), 1, r"^L3 .*FAIL")
            expect("probe: text cut by the frame fails L4", P("clipped.html"), 1, r"^L4 .*FAIL")
            expect("probe: text shown 0.3 s fails L5", P("short.html"), 1, r"^L5 .*FAIL")
            expect("probe: counter label warns W2", P("chrome.html"), 0, r"^W2 .*WARN")
            expect("probe: data-diegetic silences W2", P("diegetic.html"), 0, r"^W2 .*PASS")
            expect("probe: zones=none ignores margins", P("unsafe.html", "--zones", "none"), 0, r"GATE probe: PASS")
            style_tests(P)
            out_mp4 = j("template.mp4")
            expect("render: template to mp4", ["node", os.path.join(S, "render.mjs"), os.path.join(ROOT, "templates", "film.html"), out_mp4], 0, r"180 frames\s+1080x1920@30")
            expect("render: stills", ["node", os.path.join(S, "render.mjs"), os.path.join(ROOT, "templates", "film.html"), "--still", "0.5,3", "--out", j("stills")], 0, r"still-3_00\.png")
            expect("review: rendered template passes with events", rv("template.mp4", "--expect", "6", "--exit-required"), 0, r"cuts \(events\): 2\.00, 4\.00")
            expect("seekcheck: seek-pure mover passes S1", ["node", os.path.join(S, "seekcheck.mjs"), os.path.join(FX, "mover.html"), "--count", "5"], 0, r"^S1 seek purity\s+PASS")
            expect("seekcheck: template passes S1", ["node", os.path.join(S, "seekcheck.mjs"), os.path.join(ROOT, "templates", "film.html"), "--count", "5"], 0, r"^S1 seek purity\s+PASS")
            expect("seekcheck: path-dependent page fails S1", ["node", os.path.join(S, "seekcheck.mjs"), os.path.join(FX, "impure.html"), "--count", "5"], 1, r"^S1 seek purity\s+FAIL")
            RM = lambda out, *a: ["node", os.path.join(S, "render.mjs"), os.path.join(FX, "mover.html"), j(out), "--to", "0.4"] + list(a)
            expect("render: sharp mover", RM("sharp.mp4"), 0, r"12 frames\s+360x640@30")
            expect("render: --shutter 4 keeps the frame count", RM("blur.mp4", "--shutter", "4", "--shutter-angle", "360"), 0, r"12 frames .*shutter 4 sub-frames, 360 deg")

            def mid_pixels(f):
                r = subprocess.run(["ffmpeg", "-v", "error", "-i", j(f), "-vf", "select=eq(n\\,6),format=gray", "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True)
                return sum(1 for v in r.stdout if 45 < v < 120)
            a, b = mid_pixels("sharp.mp4"), mid_pixels("blur.mp4")
            results.append(("render: shutter smears the edge (%d vs %d mid-grey pixels)" % (a, b), a < 200 and b > 1500))
            print("%s  render: shutter smears the edge (%d vs %d mid-grey pixels)" % ("PASS" if a < 200 and b > 1500 else "FAIL", a, b))
            expect("probe: template passes", ["node", os.path.join(S, "probe.mjs"), os.path.join(ROOT, "templates", "film.html")], 0, r"GATE probe: PASS")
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
