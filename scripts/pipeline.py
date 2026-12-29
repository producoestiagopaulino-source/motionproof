#!/usr/bin/env python3
"""pipeline.py - one command for the whole chain (preflight -> stills -> mix -> preview -> approval -> half-size draft and its
review -> final render -> master -> contract), each step skipped when nothing it reads has changed, with the time of every
step printed at the end and logged.

Usage:
  python pipeline.py --init remotion|html > pipeline.json      (the whole chain with the draft; edit paths, ids and seconds)
  python pipeline.py pipeline.json [--until STEP] [--only STEP] [--force] [--dry]

pipeline.json (paths relative to it; the commands run in its folder):
  {"steps": [
     {"name": "preflight", "run": "python .../contrato.py contrato.json --lint", "inputs": ["contrato.json", "src/film/**"]},
     {"name": "stills",    "run": "node .../stills.mjs src/index.ts Film --out qa/stills", "inputs": ["src/film/**"], "outputs": ["qa/stills/sheet.jpg"], "stop": true}, ...]}
The final render is the step named "render" (or marked "final": true). It is refused (exit 2) unless earlier steps review a
draft (review.py) and check the approval (contrato.py --lint --final); either one failing stops the chain before it.
A step runs when its command, the content of any input (globs, ** recursive) or a missing output changed since its last
successful run (state in .pipeline-cache.json beside the file). A step with "outputs" that runs makes every later step run (one
without only checks, so noting the approval in the contract does not redo the preview). A failing step
stops the chain. "stop": true pauses after that step on the first run of a new input state: look at what it produced, then
run again (the step is cached, the chain goes on). --until stops after a step, --only runs one step, --force ignores the
cache, --dry prints what would run. Times go to stdout and to pipeline-times.jsonl beside the file.
Exit 0 all ran or cached, 1 a step failed, 3 paused at a stop step, 2 bad usage.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import subprocess
import sys
import time

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/")
GATES = (("review.py",), ("contrato.py", "--lint", "--final"))   # what has to pass before the final render


def template(kind):
    """The chain for a Remotion or an HTML film: the client sees 3 stills and 6 s with sound, the draft is measured, the final runs once."""
    py = lambda script, args: 'python "%s/scripts/%s" %s' % (SKILL, script, args)
    if kind == "remotion":
        src = ["src/film/**"]
        still = 'node "%s/scripts/stills.mjs" src/index.ts Film --out qa/stills --contract contrato.json' % SKILL
        rend = lambda out, half, six: "npx remotion render src/index.ts Film %s --muted%s%s" % (out, " --scale=0.5" if half else "", " --frames=0-179" if six else "")
    else:
        src = ["film/**"]
        still = 'node "%s/scripts/render.mjs" film/index.html --still 0.5,3,6 --out qa/stills' % SKILL
        rend = lambda out, half, six: 'node "%s/scripts/render.mjs" film/index.html %s%s%s' % (SKILL, out, " --scale 0.5" if half else "", " --to 6" if six else "")
    mux = lambda v, out, extra: "ffmpeg -nostdin -v error -y -i %s -i out/mix.wav -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 256k%s %s" % (v, extra, out)
    S = lambda name, run, inputs, outputs=(), **k: dict({"name": name, "run": run, "inputs": inputs, "outputs": list(outputs)}, **k)
    return {"steps": [
        S("preflight", py("contrato.py", "contrato.json --lint"), ["contrato.json"] + src),
        S("stills", still, src, ["qa/stills"]),
        S("mix", py("mixvoice.py", "--voice audio/voice.wav --music audio/bed.mp3 --duration 30 --out out/mix.wav"), ["audio/**"], ["out/mix.wav"]),
        S("preview-video", rend("out/preview-video.mp4", True, True), src, ["out/preview-video.mp4"]),
        S("preview", mux("out/preview-video.mp4", "out/preview.mp4", " -t 6"), ["out/preview-video.mp4", "out/mix.wav"], ["out/preview.mp4"], stop=True),
        S("approval", py("contrato.py", "contrato.json --lint --final"), ["contrato.json"] + src),
        S("draft", rend("out/draft.mp4", True, False), src, ["out/draft.mp4"]),
        S("draft-review", py("review.py", "out/draft.mp4 --contrato contrato.json --strict-zones --first-frame-required"), ["out/draft.mp4", "contrato.json"]),
        S("render", rend("out/film-video.mp4", False, False), src, ["out/film-video.mp4"]),
        S("mux", mux("out/film-video.mp4", "out/film-pre.mp4", ""), ["out/film-video.mp4", "out/mix.wav"], ["out/film-pre.mp4"]),
        S("master", py("master.py", "out/film-pre.mp4 out/film.mp4 --target reels --no-fade"), ["out/film-pre.mp4"], ["out/film.mp4"]),
        S("contract", py("contrato.py", "contrato.json out/film.mp4"), ["out/film.mp4", "contrato.json"])]}


def digest(base, step):
    h = hashlib.sha1(step["run"].encode("utf-8"))
    for pat in step.get("inputs", []):
        for p in sorted(glob.glob(os.path.join(base, pat), recursive=True)):
            if os.path.isfile(p):
                h.update(os.path.relpath(p, base).encode("utf-8"))
                with open(p, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pipeline", nargs="?")
    ap.add_argument("--init", choices=["remotion", "html"], help="print the chain for this kind of film")
    ap.add_argument("--until")
    ap.add_argument("--only")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if a.init:
        print(json.dumps(template(a.init), indent=1))
        return
    if not a.pipeline:
        ap.error("give pipeline.json, or --init remotion|html")
    try:
        with open(a.pipeline, "rb") as f:
            steps = json.loads(f.read())["steps"]      # bytes: UTF-8 or UTF-16 (PowerShell 5 writes UTF-16)
        assert steps and all(isinstance(s.get("name"), str) and isinstance(s.get("run"), str) for s in steps)
    except (OSError, ValueError, KeyError, AssertionError) as e:
        print("error: pipeline needs {\"steps\": [{\"name\", \"run\", \"inputs\", \"outputs\"}]}: %s" % e, file=sys.stderr)
        sys.exit(2)
    names = [s["name"] for s in steps]
    for k in (a.until, a.only):
        if k and k not in names:
            print("error: no step %s (%s)" % (k, ", ".join(names)), file=sys.stderr)
            sys.exit(2)
    is_final = lambda s: s.get("final", s["name"] == "render")
    before = lambda s, words: [g for g in steps[:steps.index(s)] if all(w in g["run"] for w in words)]
    for s in steps:
        lack = [" ".join(w) for w in GATES if is_final(s) and not before(s, w)]
        if lack:
            print("error: no step before the final render '%s' runs: %s (see --init)" % (s["name"], "; ".join(lack)), file=sys.stderr)
            sys.exit(2)
    base = os.path.dirname(os.path.abspath(a.pipeline))
    cpath = os.path.join(base, ".pipeline-cache.json")
    try:
        with open(cpath, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    table, dirty, code, t_all = [], a.force, 0, time.time()
    for s in steps:
        if a.only and s["name"] != a.only:
            continue
        d = digest(base, s)
        missing = [o for o in s.get("outputs", []) if not os.path.exists(os.path.join(base, o))]
        prev = cache.get(s["name"], {})
        run = dirty or prev.get("digest") != d or bool(missing)
        if not run:
            table.append((s["name"], "cached", 0.0))
        elif a.only and is_final(s) and any(cache.get(g["name"], {}).get("digest") != digest(base, g) for w in GATES for g in before(s, w)):
            table.append((s["name"], "REFUSED (gates not passed)", 0.0))
            code = 1
        elif a.dry:
            table.append((s["name"], "would run", 0.0))
            dirty = True
        else:
            print("== %s: %s" % (s["name"], s["run"]), flush=True)
            t0 = time.time()
            rc = subprocess.run(s["run"], shell=True, cwd=base, stdin=subprocess.DEVNULL).returncode
            dt = time.time() - t0
            if rc:
                table.append((s["name"], "FAILED (exit %d)" % rc, dt))
                code = 1
                break
            cache[s["name"]] = {"digest": digest(base, s), "at": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(dt, 1)}
            with open(cpath, "w", encoding="utf-8") as f:
                json.dump(cache, f, indent=1)
            table.append((s["name"], "ran", dt))
            dirty = dirty or bool(s.get("outputs"))
            if s.get("stop") and prev.get("digest") != cache[s["name"]]["digest"]:
                table.append(("(paused)", "look at what %s produced, then run again" % s["name"], 0.0))
                code = 3
                break
        if a.until == s["name"]:
            break
    total = time.time() - t_all
    print("\nstep            status                     seconds")
    for n, st, dt in table:
        print("%-15s %-26s %7.1f" % (n, st, dt))
    print("%-15s %-26s %7.1f" % ("total", "", total))
    if not a.dry:
        with open(os.path.join(base, "pipeline-times.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "steps": [{"name": n, "status": st, "s": round(dt, 1)} for n, st, dt in table], "total_s": round(total, 1)}) + "\n")
    sys.exit(code)


if __name__ == "__main__":
    main()
