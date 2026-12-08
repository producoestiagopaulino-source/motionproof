#!/usr/bin/env python3
"""proof.py - one command, one verdict: every gate that applies to a motion film, in one JSON and one markdown report.

Usage:
  python proof.py film.mp4 [--manifest speech.json] [--profile profiles/fala-vertical.json] [--out DIR]
                  [--expect S] [--transcribe] [--lang xx] [-- extra review.py options]

Runs review.py (R1-R7: render, dead air, ending, flashes, safe zones, sound, audio/video parity) always. With a manifest
(see speechlib.py) it also runs speech.py (S0-S8: the music and effects against the voice, measured on the residue of the mix)
and picture.py (P0-P5: effects, strips, loose graphics, repeats and cover measured against the clip behind the motion).
Without a manifest the profile defaults to default-vertical, with one to fala-vertical.
Writes DIR/proof.json and DIR/proof.md (what was measured, what was not, and why). Exit 0 PASS, 1 FAIL, 2 bad usage.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILES = os.path.join(HERE, "..", "profiles")


def sub(script, args):
    r = subprocess.run([sys.executable, os.path.join(HERE, script)] + args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return json.loads(r.stdout), r.returncode
    except ValueError:
        return None, r.returncode or 2, r.stderr.strip()[-400:]


def main():
    if "--" in sys.argv:
        k = sys.argv.index("--")
        argv, extra = sys.argv[1:k], sys.argv[k + 1:]
    else:
        argv, extra = sys.argv[1:], []
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("film")
    ap.add_argument("--manifest")
    ap.add_argument("--profile")
    ap.add_argument("--out")
    ap.add_argument("--expect", type=float)
    ap.add_argument("--transcribe", action="store_true")
    ap.add_argument("--lang")
    a = ap.parse_args(argv)
    if not os.path.isfile(a.film):
        print("error: film not found: " + a.film, file=sys.stderr)
        sys.exit(2)
    prof = a.profile or os.path.join(PROFILES, "fala-vertical.json" if a.manifest else "default-vertical.json")
    out = a.out or os.path.splitext(a.film)[0] + "-proof"
    os.makedirs(out, exist_ok=True)
    gates, measured, skipped, errors = [], [], [], []

    rv = ["--profile", prof, "--out", os.path.join(out, "review"), "--json"] + (["--expect", str(a.expect)] if a.expect else []) + extra
    res = sub("review.py", [a.film] + rv)
    rep = res[0]
    if rep is None:
        errors.append("review.py: " + (res[2] if len(res) > 2 else "failed"))
    else:
        gates += [dict(g, source="review") for g in rep["gates"]]
        measured.append("R1-R7 on %.1f s, %dx%d, sheet %s" % (rep["duration"], rep["width"], rep["height"], rep.get("sheet")))
    if a.manifest:
        with open(a.manifest, encoding="utf-8") as f:
            mf = json.load(f)
        todo = []
        if mf.get("voice") or mf.get("words"):
            todo.append(("speech.py", "speech", (["--transcribe"] if a.transcribe else []) + (["--lang", a.lang] if a.lang else [])))
        else:
            skipped.append("S0-S8: the manifest has neither voice nor words")
        todo.append(("picture.py", "picture", []))
        if mf.get("master_input"):
            mi = mf["master_input"] if os.path.isabs(mf["master_input"]) else os.path.join(os.path.dirname(os.path.abspath(a.manifest)), mf["master_input"])
            res = sub("gain.py", [mi, a.film, "--json"])
            if res[0] is None:
                errors.append("gain.py: " + (res[2] if len(res) > 2 else "failed"))
            else:
                gates += [dict(g, source="gain") for g in res[0]["gates"]]
                measured += res[0].get("measured", [])
        else:
            skipped.append("G1: no master_input in the manifest, so a master that rode the level (dynamic loudnorm) is not caught here; master.py checks its own output")
        for script, tag, more in todo:
            res = sub(script, [a.film, "--manifest", a.manifest, "--profile", prof, "--json"] + more)
            if res[0] is None:
                errors.append("%s: %s" % (script, res[2] if len(res) > 2 else "failed"))
                continue
            gates += [dict(g, source=tag) for g in res[0]["gates"]]
            measured += res[0].get("measured", [])
            skipped += res[0].get("skipped", [])
    else:
        skipped.append("no manifest: S0-S8 and P0-P5 not run (give a speech.json to measure the film against its voice and its clip)")
    result = "FAIL" if errors or any(g["status"] == "FAIL" for g in gates) else "PASS"
    report = {"film": os.path.abspath(a.film), "profile": os.path.basename(prof), "result": result, "gates": gates, "measured": measured, "skipped": skipped, "errors": errors}
    with open(os.path.join(out, "proof.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    md = ["# Proof: %s" % os.path.basename(a.film), "", "RESULT **%s** (profile %s)" % (result, report["profile"]), "", "| gate | name | status | what was measured |", "|---|---|---|---|"]
    md += ["| %s | %s | %s | %s |" % (g["id"], g["name"], g["status"], g["detail"].replace("|", "/")) for g in gates]
    md += ["", "## Measured"] + ["- " + x for x in measured] + ["", "## Not measured"] + ["- " + x for x in skipped or ["nothing skipped"]]
    if errors:
        md += ["", "## Errors"] + ["- " + e for e in errors]
    with open(os.path.join(out, "proof.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    for g in gates:
        print("%s %-26s %-4s  %s" % (g["id"], g["name"], g["status"], g["detail"][:240]))
    for e in errors:
        print("ERROR " + e)
    for x in skipped:
        print("note: " + x)
    print("report %s" % os.path.join(out, "proof.md"))
    print("RESULT " + result)
    sys.exit(1 if result == "FAIL" else 0)


if __name__ == "__main__":
    main()
