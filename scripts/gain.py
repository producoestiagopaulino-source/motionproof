#!/usr/bin/env python3
"""gain.py - did the master change the soundtrack by ONE gain, or did it ride the level? (needs numpy)

Usage:
  python gain.py before.mp4 after.mp4 [--fade 1.0] [--win 1.0] [--warn-db 0.5] [--fail-db 1.0] [--floor-db -55] [--expect-db G] [--json]

Compares the audio of a film before and after mastering window by window (default 1 s): gain = level after - level before.
A linear loudness pass applies one constant gain. If the normaliser falls back to its dynamic mode (the target needs more
headroom than the true peak allows, or the loudness range is too wide) it raises the quiet parts and lowers the loud ones:
a music bed that sat 30 dB under the voice in a pause comes up with every breath, and nothing in R1-R6 sees it because the
loudness and the peak still land on target.
  G1  uniform master gain   every window outside the final fade (--fade s) and outside digital silence (--floor-db) has the
                            same gain as the reference (--expect-db, else the median window): a window ABOVE it (a quiet part raised)
                            WARN beyond --warn-db, FAIL beyond --fail-db; a window BELOW it (a limiter on a loud part) WARN beyond
                            --drop-warn-db 1.0, FAIL beyond --drop-fail-db 3.0
Exit: 0 pass or warn, 1 fail, 2 bad usage. master.py runs this on its own output and retries with a fixed gain.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from speechlib import SR, die, gate, print_gates, read_audio, np  # noqa: E402


def window_db(x, win):
    n = len(x) // win
    if n == 0:
        return np.zeros(0)
    w = x[: n * win].reshape(n, win).astype("float64")
    return 10 * np.log10(np.maximum((w * w).mean(axis=1), 1e-12))


def measure(before, after, fade=1.0, win_s=1.0, warn_db=0.5, fail_db=1.0, floor_db=-55.0, expect_db=None, drop_warn_db=1.0, drop_fail_db=3.0):
    """Per-window gain of `after` over `before`. Returns a dict (windows, median_db, worst, status, detail).
    The reference gain is expect_db when given (master.py knows it: target LUFS - measured LUFS), else the median window.
    A window above the reference is a quiet part the normaliser raised (warn_db / fail_db); a window below it is usually a limiter
    taking a loud part down, which is legitimate in moderation (drop_warn_db / drop_fail_db)."""
    a, b = read_audio(before), read_audio(after)
    n = min(len(a), len(b))
    if n < SR * 2 * win_s:
        return {"status": "WARN", "detail": "audio shorter than two windows, gain not measured", "windows": [], "median_db": None, "worst": []}
    a, b = a[:n], b[:n]
    win = int(SR * win_s)
    da, db_ = window_db(a, win), window_db(b, win)
    t0 = np.arange(len(da)) * win_s
    keep = (da > floor_db) & (db_ > floor_db - 10) & (t0 + win_s <= n / SR - fade - 0.05)
    if keep.sum() < 2:
        return {"status": "WARN", "detail": "fewer than two usable windows (silence or fade only)", "windows": [], "median_db": None, "worst": []}
    delta = db_ - da
    med = float(np.median(delta[keep]))
    ref = med if expect_db is None else float(expect_db)
    dev = delta - ref
    wins = [{"t": float(t0[i]), "gain_db": round(float(delta[i]), 2), "dev_db": round(float(dev[i]), 2)} for i in range(len(da)) if keep[i]]
    def sev(w):                                       # how far over its own limit a window is
        return w["dev_db"] / fail_db if w["dev_db"] > 0 else -w["dev_db"] / drop_fail_db
    worst = sorted(wins, key=lambda w: -sev(w))[:5]
    top = worst[0]["dev_db"]
    over = lambda lim, dlim: [w for w in wins if (w["dev_db"] > lim if w["dev_db"] > 0 else -w["dev_db"] > dlim)]
    status = "FAIL" if over(fail_db, drop_fail_db) else ("WARN" if over(warn_db, drop_warn_db) else "PASS")
    spread = max(w["gain_db"] for w in wins) - min(w["gain_db"] for w in wins)
    detail = "gain %+.2f dB (%s, %d windows of %.1f s); largest deviation %+.2f dB at %.1f s, spread %.2f dB (rise warn > %.1f fail > %.1f, drop warn > %.1f fail > %.1f)" % (
        ref, "expected" if expect_db is not None else "median", len(wins), win_s, top, worst[0]["t"], spread, warn_db, fail_db, drop_warn_db, drop_fail_db)
    if status != "PASS":
        detail += "; windows: " + ", ".join("%.0f s %+.1f dB" % (w["t"], w["dev_db"]) for w in worst if w["dev_db"] > warn_db or -w["dev_db"] > drop_warn_db)
        rise = max(w["dev_db"] for w in wins)
        detail += (" - a quiet part was RAISED: the master rode the level (dynamic normalisation?), use one fixed gain" if rise > warn_db
                   else " - only drops: a limiter taking loud windows down looks like this (a quiet window RAISED would be a normaliser riding the level)")
    return {"status": status, "detail": detail, "windows": wins, "median_db": med, "ref_db": ref, "worst": worst, "spread_db": spread,
            "max_rise_db": max(0.0, max(w["dev_db"] for w in wins)), "max_drop_db": max(0.0, -min(w["dev_db"] for w in wins))}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--fade", type=float, default=1.0)
    ap.add_argument("--win", type=float, default=1.0)
    ap.add_argument("--warn-db", type=float, default=0.5)
    ap.add_argument("--fail-db", type=float, default=1.0)
    ap.add_argument("--floor-db", type=float, default=-55.0)
    ap.add_argument("--expect-db", type=float, help="the gain the master meant to apply (default: the median window)")
    ap.add_argument("--drop-warn-db", type=float, default=1.0)
    ap.add_argument("--drop-fail-db", type=float, default=3.0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    for p in (a.before, a.after):
        if not os.path.isfile(p):
            die("not found: " + p)
    m = measure(a.before, a.after, a.fade, a.win, a.warn_db, a.fail_db, a.floor_db, a.expect_db, a.drop_warn_db, a.drop_fail_db)
    gates = []
    gate(gates, "G1", "uniform master gain", m["status"], m["detail"], median_db=m["median_db"], spread_db=m.get("spread_db"))
    if a.json:
        print(json.dumps({"gates": gates, "windows": m["windows"], "measured": ["G1 %d windows of %.1f s" % (len(m["windows"]), a.win)], "skipped": []}))
        sys.exit(1 if m["status"] == "FAIL" else 0)
    print_gates(gates, "gain %s -> %s" % (os.path.basename(a.before), os.path.basename(a.after)))
    sys.exit(1 if m["status"] == "FAIL" else 0)


if __name__ == "__main__":
    main()
