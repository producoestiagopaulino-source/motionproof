#!/usr/bin/env python3
"""pipeline.py - one command for the whole chain (preflight -> stills -> render -> mix -> master -> contract -> pack), each
step skipped when nothing it reads has changed, with the time of every step printed at the end and logged.

Usage:
  python pipeline.py pipeline.json [--until STEP] [--only STEP] [--force] [--dry]

pipeline.json (paths relative to it; the commands run in its folder):
  {"steps": [
     {"name": "preflight", "run": "python .../contrato.py contrato.json --lint", "inputs": ["contrato.json", "src/film/**"]},
     {"name": "stills",    "run": "node .../stills.mjs src/index.ts Film --out qa/stills --cues cues.json", "inputs": ["src/film/**", "cues.json"], "outputs": ["qa/stills/sheet.jpg"], "stop": true},
     {"name": "render",    "run": "npx remotion render ...", "inputs": ["src/film/**"], "outputs": ["out/film-video.mp4"]},
     {"name": "mix",       "run": "python tools/mix.py", "inputs": ["tools/mix.py", "audio/**"], "outputs": ["out/film-pre.mp4"]},
     {"name": "master",    "run": "python .../master.py out/film-pre.mp4 out/film.mp4 --target reels", "inputs": ["out/film-pre.mp4"], "outputs": ["out/film.mp4"]},
     {"name": "contract",  "run": "python .../contrato.py contrato.json", "inputs": ["out/film.mp4", "contrato.json"]}]}
A step runs when its command, the content of any input (globs, ** recursive) or a missing output changed since its last
successful run (state in .pipeline-cache.json beside the file). A step that runs makes every later step run. A failing step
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
    ap.add_argument("pipeline")
    ap.add_argument("--until")
    ap.add_argument("--only")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    try:
        with open(a.pipeline, encoding="utf-8") as f:
            steps = json.load(f)["steps"]
        assert steps and all(isinstance(s.get("name"), str) and isinstance(s.get("run"), str) for s in steps)
    except (OSError, ValueError, KeyError, AssertionError) as e:
        print("error: pipeline needs {\"steps\": [{\"name\", \"run\", \"inputs\", \"outputs\"}]}: %s" % e, file=sys.stderr)
        sys.exit(2)
    names = [s["name"] for s in steps]
    for k in (a.until, a.only):
        if k and k not in names:
            print("error: no step %s (%s)" % (k, ", ".join(names)), file=sys.stderr)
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
        elif a.dry:
            table.append((s["name"], "would run", 0.0))
            dirty = True
        else:
            print("== %s: %s" % (s["name"], s["run"]), flush=True)
            t0 = time.time()
            rc = subprocess.run(s["run"], shell=True, cwd=base).returncode
            dt = time.time() - t0
            if rc:
                table.append((s["name"], "FAILED (exit %d)" % rc, dt))
                code = 1
                break
            cache[s["name"]] = {"digest": digest(base, s), "at": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(dt, 1)}
            with open(cpath, "w", encoding="utf-8") as f:
                json.dump(cache, f, indent=1)
            table.append((s["name"], "ran", dt))
            dirty = True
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
