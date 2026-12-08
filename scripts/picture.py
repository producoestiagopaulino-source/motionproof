#!/usr/bin/env python3
"""picture.py - picture gates for a film whose speech comes from a clip somebody recorded (needs numpy).

Usage:
  python picture.py film.mp4 --manifest speech.json [--profile P.json] [--source clip.mp4] [--speech A B] [--source-start S]
                    [--cues cues.json] [--out DIR] [--json]

The film's speech picture must be the recorded clip, framed and at most slowly zoomed: no transition, whip, shake, light band,
vignette, dark strip or loose graphic while a person talks. The clip is the reference, so each of these becomes a number:
the clip is mapped onto every film frame (scale and shift searched per frame) and what does not match is measured.

Gates (FAIL = exit 1):
  P0 source      the clip really is under the speech (median match >= 0.5); otherwise nothing below can be trusted
  P1 edge strip  no film edge (left, right, top, bottom) that is dark or different while the clip's same edge is not
  P2 camera      the framing zooms slowly (<= 4 %/s), stays inside 0.96-1.20 of the opening framing, does not shift; the match
                 to the clip does not drop (whip, blur, punch zoom, grade flash)
  P3 elements    every graphic over the speech is declared (overlay_zones or cues "visual"); none shows before its entrance cue
                 (a logo piece waiting on screen); none is cut by the frame edge
  P4 repeats     no footage repeats at another point of the film (4 fps fingerprints), none of the clip shows outside the speech
Without --source P1-P3 cannot compare with the clip: P1 looks for flat dark strips only, P2 and P3 are reported as not measured.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from speechlib import defaults, die, gate, load_cues, load_manifest, np, print_gates, probe, read_gray, runs, video_size

W0 = 136                                              # analysis width; height follows the film's aspect


def zn(x):
    x = x.astype("float32").ravel()
    x = x - x.mean()
    return x / (np.linalg.norm(x) + 1e-6)


def mapping(h, w, s, tx, ty):
    """Index arrays that resample a source frame onto the film grid: film = source seen at scale s, shifted by (tx, ty) px."""
    yi = np.rint((np.arange(h) - (h - 1) / 2) / s + (h - 1) / 2 + ty).astype(int)
    xi = np.rint((np.arange(w) - (w - 1) / 2) / s + (w - 1) / 2 + tx).astype(int)
    valid = ((yi >= 0) & (yi < h))[:, None] & ((xi >= 0) & (xi < w))[None, :]
    return np.clip(yi, 0, h - 1), np.clip(xi, 0, w - 1), valid


def warp(S, mp):
    return S[mp[0][:, None], mp[1][None, :]]


def score(F, S, mp, keep):
    """Zero-mean normalised correlation of a film frame with the mapped source frame over the valid, undeclared pixels."""
    m = mp[2] & keep
    if m.sum() < 0.5 * keep.sum() or m.sum() < 50:
        return -1.0
    a, b = F[m].astype("float32"), warp(S, mp)[m].astype("float32")
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-6))


def tscore(F, S, mp, keep, trim=0.2):
    """Like score, but the worst 20 % of the pixels (a caption, a badge) are dropped twice after a brightness fit, so a graphic
    does not read as a different picture while a whip, a blur or a grade flash still does."""
    m = mp[2] & keep
    a, b = F[m].astype("float32"), warp(S, mp)[m].astype("float32")
    ok = np.ones(len(a), dtype=bool)
    for _ in range(3):
        bb = b[ok] - b[ok].mean()
        k = float((bb * (a[ok] - a[ok].mean())).sum() / ((bb * bb).sum() + 1e-6))
        r = np.abs(a - (k * (b - b[ok].mean()) + a[ok].mean()))
        ok = r <= np.percentile(r[ok], 100 * (1 - trim))
    x, y = a[ok] - a[ok].mean(), b[ok] - b[ok].mean()
    return float((x * y).sum() / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-6))


def best_params(F, S, keep, scales, shifts, step=1):
    """Grid search of the mapping at half resolution; returns (score, s, tx, ty)."""
    Fh, Sh, kh = F[::2, ::2], S[::2, ::2], keep[::2, ::2]
    h, w = Fh.shape
    best = (-2.0, 1.0, 0.0, 0.0)
    for s in scales:
        for ty in shifts:
            for tx in shifts:
                sc = score(Fh, Sh, mapping(h, w, s, tx / 2.0, ty / 2.0), kh)
                if sc > best[0]:
                    best = (sc, s, tx, ty)
    return best


def blur(a, times=2):
    """3x3 box blur (twice): the film is resampled smoothly, the clip here by index, so thin edges differ by aliasing alone."""
    for _ in range(times):
        p = np.pad(a, 1, mode="edge")
        a = sum(p[i:i + a.shape[0], j:j + a.shape[1]] for i in range(3) for j in range(3)) / 9.0
    return a


def components(flag):
    """4-connected components of a boolean grid -> list of [(r, c)]."""
    seen = np.zeros_like(flag, dtype=bool)
    out = []
    for r, c in zip(*np.nonzero(flag)):
        if seen[r, c]:
            continue
        stack, comp = [(r, c)], []
        seen[r, c] = True
        while stack:
            y, x = stack.pop()
            comp.append((y, x))
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < flag.shape[0] and 0 <= xx < flag.shape[1] and flag[yy, xx] and not seen[yy, xx]:
                    seen[yy, xx] = True
                    stack.append((yy, xx))
        out.append(comp)
    return out


def inter(b1, b2):
    return b1[0] < b2[0] + b2[2] and b2[0] < b1[0] + b1[2] and b1[1] < b2[1] + b2[3] and b2[1] < b1[1] + b1[3]


def fingerprints(film, fps, w=24):
    h = max(2, int(round(w * H_FILM / W_FILM)))
    fr = read_gray(film, w, h, fps).astype("float32")
    return fr


def repeat_runs(Z, motion, fps, cfg, allow):
    """Runs of consecutive samples (i..i+k) matching (j..j+k) far apart in time; Z rows are z-scored fingerprints."""
    C = Z @ Z.T
    n = len(Z)
    gap = int(round(cfg["repeat_gap_s"] * fps))
    need = max(2, int(round(cfg["repeat_min_s"] * fps)))
    out = []
    for d in range(gap, n):
        diag = np.diagonal(C, d)
        ok = (diag > cfg["repeat_corr"]) & motion[: n - d] & motion[d:]
        for s, e in runs(ok, need):
            a0, b0 = s / fps, (s + d) / fps
            if any(x <= a0 and b0 + (e - s) / fps <= y for x, y in allow):
                continue
            out.append((round(a0, 2), round(b0, 2), round((e - s) / fps, 2)))
    # keep the first of each overlapping family
    out.sort()
    keep = []
    for r in out:
        if not any(abs(r[0] - k[0]) < k[2] and abs(r[1] - k[1]) < k[2] for k in keep):
            keep.append(r)
    return keep


def main():
    global W_FILM, H_FILM
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--manifest")
    known, _ = pre.parse_known_args()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("film")
    ap.add_argument("--manifest")
    ap.add_argument("--profile")
    ap.add_argument("--source")
    ap.add_argument("--source-start", type=float)
    ap.add_argument("--speech", nargs=2, type=float)
    ap.add_argument("--cues")
    ap.add_argument("--out")
    ap.add_argument("--json", action="store_true")
    a_ = ap.parse_args()
    if not os.path.isfile(a_.film):
        die("film not found: " + a_.film)
    m = load_manifest(a_.manifest)
    for k in ("source", "cues"):
        if getattr(a_, k):
            m[k] = getattr(a_, k)
    if a_.source_start is not None:
        m["source_start"] = a_.source_start
    if a_.speech:
        m["speech"] = a_.speech
    cfg = defaults("picture", a_.profile)
    W_FILM, H_FILM = video_size(a_.film)
    info = probe(a_.film)
    dur = float(info["format"]["duration"])
    H0 = int(round(W0 * H_FILM / W_FILM / 2)) * 2
    fps = cfg["fps"]
    gates, measured, skipped = [], [], []
    G = lambda *x, **k: gate(gates, *x, **k)
    _, vis = load_cues(m)
    zones = [tuple(z) for z in m.get("overlay_zones", [])]
    allow = [tuple(x) for x in m.get("allow_repeat", [])]
    speech = tuple(m["speech"]) if m.get("speech") else None
    src_path = m.get("source")

    geom = None
    keep = np.ones((H0, W0), dtype=bool)                  # pixels compared with the clip: declared graphic zones are left out
    for x, y, w, h in zones:
        keep[int(y * H0): int(np.ceil((y + h) * H0)), int(x * W0): int(np.ceil((x + w) * W0))] = False

    if src_path and speech:
        t0, t1 = speech
        F = read_gray(a_.film, W0, H0, fps, start=t0, dur=t1 - t0)
        S = read_gray(src_path, W0, H0, fps, start=float(m.get("source_start", 0.0)), dur=t1 - t0, fit=m.get("source_fit", "cover"))
        n = min(len(F), len(S))
        if n < 5:
            die("fewer than 5 frames in the speech span: check speech and source_start")
        F, S = F[:n], S[:n]
        times = [t0 + i / fps for i in range(n)]
        act = np.array([t0 + cfg["transition_s"] <= t <= t1 - cfg["transition_s"] for t in times])   # entry and exit of the speech may move
        # opening framing: coarse search on 5 frames, then refine
        picks = np.linspace(0, n - 1, 5).astype(int)
        scales = np.arange(0.95, 1.40, 0.01)
        shifts = list(range(-12, 13, 3))
        allpx = np.ones_like(keep)                         # the framing is found on the whole picture (graphics trimmed), not on the undeclared rest
        cand = [best_params(F[i], S[i], allpx, scales, shifts) for i in picks]
        sc0, s0, tx0, ty0 = sorted(cand)[len(cand) // 2]
        best = (-2, s0, tx0, ty0)
        for s in np.arange(s0 - 0.02, s0 + 0.0201, 0.005):
            for ty in np.arange(ty0 - 3, ty0 + 3.01, 1.0):
                for tx in np.arange(tx0 - 3, tx0 + 3.01, 1.0):
                    v = float(np.median([tscore(F[i], S[i], mapping(H0, W0, s, tx, ty), allpx) for i in picks[1:4]]))
                    if v > best[0]:
                        best = (v, s, tx, ty)
        base_sc, s0, tx0, ty0 = best
        geom = (s0, tx0, ty0)
        # per frame: zoom and shift around the opening framing
        track = []
        prev = (s0, tx0, ty0)
        Fh, Sh, kh = F[:, ::2, ::2], S[:, ::2, ::2], keep[::2, ::2]
        for i in range(n):
            bs, bx, by = prev
            top = (-2.0, bs, bx, by)
            for s in [bs + d for d in (-0.04, -0.02, 0, 0.02, 0.04)]:
                if not (s0 * cfg["zoom_rel_min"] - 0.05 <= s <= s0 * cfg["zoom_rel_max"] + 0.05):
                    continue
                for ty in (by - 2, by, by + 2):
                    for tx in (bx - 2, bx, bx + 2):
                        sc = score(Fh[i], Sh[i], mapping(Fh.shape[1], Fh.shape[2], s, tx / 2.0, ty / 2.0), kh)
                        if sc > top[0]:
                            top = (sc, s, tx, ty)
            if top[0] < 0.6 * max(base_sc, 0.1):           # lost: full search for the next frame
                top = best_params(F[i], S[i], keep, np.arange(s0 * 0.95, s0 * 1.25, 0.02), list(range(-12, 13, 4)))
            # a framing other than the opening one counts only when it fits clearly better (flat, blurred frames fit anything)
            at_base = score(Fh[i], Sh[i], mapping(Fh.shape[1], Fh.shape[2], s0, tx0 / 2.0, ty0 / 2.0), kh)
            if top[0] - at_base < 0.10:
                top = (at_base, s0, tx0, ty0)
            fin = tscore(F[i], S[i], mapping(H0, W0, top[1], top[2], top[3]), keep)
            track.append((fin, top[1], top[2], top[3]))
            prev = (top[1], top[2], top[3])
        M = np.array([t[0] for t in track])
        SC = np.array([t[1] for t in track])
        TX = np.array([t[2] for t in track])
        TY = np.array([t[3] for t in track])
        med = float(np.median(M[act])) if act.any() else float(np.median(M))

        # P0
        G("P0", "source under speech", "PASS" if med >= cfg["align_min"] else "FAIL",
          "median match %.2f (needs %.2f); opening framing x%.2f, shift %+.0f,%+.0f px of %d" % (med, cfg["align_min"], s0, tx0, ty0, W0) + ("" if med >= cfg["align_min"] else "; the clip is not what the film shows (check source_start, speech, source)"),
          median_match=round(med, 3), scale=round(s0, 3))
        measured.append("P0-P3 over %d frames at %g fps (%.1f-%.1f s) against the clip" % (n, fps, t0, t1))

        if med >= cfg["align_min"]:
            # P1 edge strips
            e = max(2, int(cfg["edge_px"] * W0 / 270.0 + 0.5))
            lo_y, hi_y, lo_x, hi_x = int(H0 * 0.2), int(H0 * 0.8), int(W0 * 0.2), int(W0 * 0.8)
            bad, flagged = [], 0
            for i in range(n):
                if not act[i]:
                    continue
                mp = mapping(H0, W0, track[i][1], track[i][2], track[i][3])
                Sm = warp(S[i], mp).astype("float32")
                V = mp[2]
                Fi = F[i].astype("float32")
                mid = float(Fi[lo_y:hi_y, lo_x:hi_x].mean())
                sides = {"left": (slice(lo_y, hi_y), slice(0, e), slice(lo_y, hi_y), slice(e, 3 * e)),
                         "right": (slice(lo_y, hi_y), slice(W0 - e, W0), slice(lo_y, hi_y), slice(W0 - 3 * e, W0 - e)),
                         "top": (slice(0, e), slice(lo_x, hi_x), slice(e, 3 * e), slice(lo_x, hi_x)),
                         "bottom": (slice(H0 - e, H0), slice(lo_x, hi_x), slice(H0 - 3 * e, H0 - e), slice(lo_x, hi_x))}
                hit = []
                for nm, (ys, xs, yi, xi) in sides.items():
                    if not V[ys, xs].all():
                        continue
                    ef, es = float(Fi[ys, xs].mean()), float(Sm[ys, xs].mean())
                    inner = abs(float(Fi[yi, xi].mean()) - float(Sm[yi, xi].mean()))
                    # dark against the clip's own edge: a bright clip (edge 245) with a black strip of 4 % reads 16 after scaling, over the absolute 14
                    dark_new = ef < max(cfg["edge_dark"], 0.2 * es) and mid > cfg["edge_mid_min"] and es >= cfg["edge_src_dark"] and es - ef >= cfg["edge_strip_delta"]
                    band = abs(ef - es) > cfg["edge_strip_delta"] and inner < 12
                    if dark_new or band:
                        hit.append((nm, round(ef, 0), round(es, 0)))
                if hit:
                    flagged += 1
                    bad.append((round(times[i], 1), hit))
            G("P1", "edge strips vs the clip", "FAIL" if flagged > cfg["edge_max_frames"] else "PASS",
              ("%d frames with an edge dark or different from the clip (limit %d), e.g. %s" % (flagged, cfg["edge_max_frames"], "; ".join("%.1fs %s" % (t, ",".join("%s film %d clip %d" % h for h in hs)) for t, hs in bad[:4])))
              if flagged > cfg["edge_max_frames"] else "%d frames checked, %d with a changed edge (limit %d)" % (n, flagged, cfg["edge_max_frames"]),
              frames=flagged)

            # per-frame tone and sharpness against the clip: a dim, a flash, a vignette or a blur that the clip does not have
            LUM, SHP = np.zeros(n), np.ones(n)
            for i in range(n):
                mp = mapping(H0, W0, track[i][1], track[i][2], track[i][3])
                Sm, Fi, V = warp(S[i], mp).astype("float32"), F[i].astype("float32"), mp[2] & keep
                if V.sum() < 100:
                    continue
                LUM[i] = float(Fi[V].mean() - Sm[V].mean())
                grad = lambda a: float(np.abs(np.diff(a, axis=0)).mean() + np.abs(np.diff(a, axis=1)).mean()) + 1e-3
                SHP[i] = grad(Fi) / grad(Sm)
            lum_dev = np.where(act, np.abs(LUM - np.median(LUM[act])), 0.0)
            shp_dev = np.where(act, SHP / max(np.median(SHP[act]), 1e-3), 1.0)
            # P2 camera and match
            rel = SC / s0
            issues = []
            if rel[act].min() < cfg["zoom_rel_min"] or rel[act].max() > cfg["zoom_rel_max"]:
                issues.append("framing x%.2f-x%.2f of the opening (allowed %.2f-%.2f)" % (rel[act].min(), rel[act].max(), cfg["zoom_rel_min"], cfg["zoom_rel_max"]))
            k = max(1, int(round(0.5 * fps)))
            # The tracker moves in steps of 0.02, so a slow zoom of 0.16 %/s arrives as one 2 % jump (read as 4 %/s over 0.5 s).
            # The rate is taken on the framing smoothed over 1 s: a staircase becomes its slope, a punch zoom (10 % in 0.3 s) stays a spike.
            w_ = max(3, int(round(1.0 * fps)) | 1)
            pad = np.pad(np.log(rel), (w_ // 2, w_ // 2), mode="edge")
            rel_s = np.exp(np.convolve(pad, np.ones(w_) / w_, mode="valid"))
            rates = [abs(np.log(rel_s[i + k] / rel_s[i])) / (k / fps) if act[i] and act[i + k] else 0.0 for i in range(n - k)]
            if rates and max(rates) > cfg["zoom_rate_max"]:
                i = int(np.argmax(rates))
                issues.append("zoom %.1f %%/s at %.1f s (limit %.0f)" % (100 * max(rates), times[i], 100 * cfg["zoom_rate_max"]))
            sh = np.hypot(TX - np.median(TX[act]), TY - np.median(TY[act])) / W0
            sh_bad = [i for i in range(n) if sh[i] > 0.02 and act[i]]
            if len(sh_bad) >= 2:
                issues.append("framing shifts %.1f %% of the width at %.1f s (%d frames)" % (100 * sh.max(), times[int(np.argmax(sh))], len(sh_bad)))
            drop = np.where(act, med - M, 0.0)
            need = max(1, int(round(cfg["match_min_s"] * fps)))
            drops = [(round(times[s], 1), round((e - s) / fps, 1), round(float(drop[s:e].max()), 2)) for s, e in runs(drop > cfg["match_drop"], need)]
            singles = [(round(times[i], 1), 0.1, round(float(drop[i]), 2)) for i in range(n) if drop[i] > cfg["match_drop_single"]]
            tone = [(round(times[a_], 1), round((b_ - a_) / fps, 1), round(float(lum_dev[a_:b_].max()), 0)) for a_, b_ in runs(lum_dev > cfg["tone_delta"], 2)]
            if tone:
                issues.append("brightness differs from the clip at %s (time, seconds, levels): a dim, flash or vignette" % ", ".join(str(x) for x in tone[:4]))
            soft = [(round(times[a_], 1), round((b_ - a_) / fps, 1), round(float(shp_dev[a_:b_].min()), 2)) for a_, b_ in runs(shp_dev < cfg["sharp_ratio"], 2)]
            if soft:
                issues.append("softer than the clip at %s (time, seconds, sharpness ratio): a blur the clip does not have" % ", ".join(str(x) for x in soft[:4]))
            allv = sorted(set(drops + singles))
            if allv:
                issues.append("picture differs from the clip at %s (time, seconds, match lost)" % ", ".join(str(x) for x in allv[:6]))
            G("P2", "camera and effects", "FAIL" if issues else "PASS", "; ".join(issues) if issues else "framing x%.2f-x%.2f, max zoom %.1f %%/s, max shift %.1f %%, match %.2f-%.2f (first and last %.1f s of the speech are left out)" % (rel[act].min(), rel[act].max(), 100 * max(rates or [0]), 100 * sh[act].max(), M[act].min(), M[act].max(), cfg["transition_s"]),
              zoom_min=round(float(rel[act].min()), 3), zoom_max=round(float(rel[act].max()), 3), match_min=round(float(M[act].min()), 3), issues=len(issues))

            # P3 elements: blocks that differ from the clip after a brightness fit, tracked over time
            bs = max(4, int(cfg["block_px"] * W0 / 270.0))
            gr, gc = H0 // bs, W0 // bs
            open_tracks, done = [], []
            cover, prot = np.zeros(n), np.zeros(n)
            pbox = [tuple(b) for b in m.get("protect", [])]
            for i in range(n):
                if not act[i]:
                    continue
                mp = mapping(H0, W0, track[i][1], track[i][2], track[i][3])
                Sm = blur(warp(S[i], mp).astype("float32"))
                Fi = blur(F[i].astype("float32"))
                V = mp[2]
                sel = V & keep
                if sel.sum() < 100:
                    continue
                A = np.stack([Sm[sel], np.ones(sel.sum(), dtype="float32")], 1)
                coef = np.linalg.lstsq(A, Fi[sel], rcond=None)[0]
                R = np.abs(Fi - (coef[0] * Sm + coef[1])) * V
                B = R[: gr * bs, : gc * bs].reshape(gr, bs, gc, bs).mean(axis=(1, 3))
                flag = B > cfg["block_delta"]
                cover[i] = float(flag.mean())                  # all graphics, declared or not: how much of the clip they hide
                if pbox:
                    cells = [(y, x) for y in range(gr) for x in range(gc) if any(bx <= (x + .5) / gc <= bx + bw and by <= (y + .5) / gr <= by + bh for bx, by, bw, bh in pbox)]
                    prot[i] = float(np.mean([flag[y, x] for y, x in cells])) if cells else 0.0
                for y in range(gr):
                    for x in range(gc):
                        cx, cy = (x + 0.5) / gc, (y + 0.5) / gr
                        if any(zx <= cx <= zx + zw and zy <= cy <= zy + zh for zx, zy, zw, zh in zones):
                            flag[y, x] = False
                comps = components(flag)
                used = set()
                for comp in comps:
                    cells = set(comp)
                    near = {(y + dy, x + dx) for y, x in comp for dy in (-1, 0, 1) for dx in (-1, 0, 1)}
                    hit = next((k_ for k_, t in enumerate(open_tracks) if t["last"] == i - 1 and t["cells"] & near and k_ not in used), None)
                    if hit is None:
                        open_tracks.append({"first": i, "last": i, "cells": set(cells), "max": len(cells), "touch": False})
                        used.add(len(open_tracks) - 1)
                    else:
                        t = open_tracks[hit]
                        t["last"] = i
                        t["cells"] |= cells
                        t["max"] = max(t["max"], len(cells))
                        used.add(hit)
                still = []
                for t in open_tracks:
                    (still if t["last"] == i else done).append(t)
                open_tracks = still
            done += open_tracks
            tracks = []
            for t in done:
                ys, xs = [c[0] for c in t["cells"]], [c[1] for c in t["cells"]]
                box = (min(xs) / gc, min(ys) / gr, (max(xs) - min(xs) + 1) / gc, (max(ys) - min(ys) + 1) / gr)
                tracks.append({"t0": times[t["first"]], "t1": times[t["last"]] + 1.0 / fps, "box": box, "max": t["max"], "cells": t["cells"],
                               "edge": min(xs) == 0 or min(ys) == 0 or max(xs) == gc - 1 or max(ys) == gr - 1})
            tracks = [t for t in tracks if t["max"] >= cfg["overlay_min_blocks"] and (t["t1"] - t["t0"] >= 0.2 or t["max"] >= 6)]
            has_decl = bool(zones or vis)
            bad, warn = [], []
            for t in tracks:
                dsc = "%.1f-%.1fs at x%.0f%% y%.0f%% (%.0f%% x %.0f%%)" % (t["t0"], t["t1"], 100 * t["box"][0], 100 * t["box"][1], 100 * t["box"][2], 100 * t["box"][3])
                cue = next((c for c in vis if c["t"] - 0.3 <= t["t1"] and c["t"] + float(c.get("dur", 3.0)) + 0.5 >= t["t0"] and (not c.get("bbox") or inter(tuple(c["bbox"]), tuple(t["box"]))) and c["t"] + float(c.get("dur", 3.0)) + 0.5 >= t["t0"]), None)
                if cue is not None:
                    if t["t0"] < cue["t"] - cfg["overlay_early_s"] and t["t1"] > cue["t"]:
                        bad.append("%s (%s) shows %.1f s before its entrance at %.1fs" % (cue.get("kind", "element"), dsc, cue["t"] - t["t0"], cue["t"]))
                    if t["edge"] and not cue.get("bleed"):
                        warn.append("%s touches the frame edge (%s): is it cut?" % (cue.get("kind", "element"), dsc))
                elif has_decl:
                    bad.append("undeclared graphic over the speech: " + dsc)
                else:
                    warn.append("graphic over the speech, not declared: " + dsc)
                    if t["edge"]:
                        warn.append("  touching the frame edge: " + dsc)
            G("P3", "graphics over speech", "FAIL" if bad else "WARN" if warn else "PASS", "; ".join((bad + warn)[:6]) if (bad or warn) else "no block differs from the clip by more than %d levels outside the declared zones" % cfg["block_delta"], tracks=len(tracks),
              list=[[round(t["t0"], 1), round(t["t1"], 1), [round(x, 2) for x in t["box"]], t["max"]] for t in tracks])
            # P5: how much of the clip the motion hides
            win = max(1, int(round(0.5 * fps)))
            sustained = lambda v, lim: [(round(times[a_], 1), round((b_ - a_) / fps, 1), round(float(v[a_:b_].max()), 2)) for a_, b_ in runs(np.where(act, v, 0) > lim, win)]
            big = sustained(cover, cfg["cover_max"])
            hid = sustained(prot, cfg["protect_max"]) if pbox else []
            msg = []
            if big:
                msg.append("graphics hide more than %.0f %% of the picture at %s (time, seconds, share)" % (100 * cfg["cover_max"], ", ".join(str(x) for x in big[:4])))
            if hid:
                msg.append("graphics over the protected subject at %s" % ", ".join(str(x) for x in hid[:4]))
            G("P5", "graphics vs the clip", "FAIL" if msg else "PASS", "; ".join(msg) if msg else "graphics hide at most %.0f %% of the picture (mean %.1f %%)%s" % (100 * cover[act].max(), 100 * cover[act].mean(), ("; protected subject covered at most %.0f %%" % (100 * prot[act].max())) if pbox else "; no protected area declared (manifest \"protect\")"), cover_max=round(float(cover[act].max()), 3), cover_mean=round(float(cover[act].mean()), 3))
            if not has_decl:
                skipped.append("P3: nothing declared (overlay_zones or cues \"visual\"), so every graphic is only a warning")
    else:
        why = "no source clip" if not src_path else "no speech span"
        for gid, nm in (("P0", "source under speech"), ("P1", "edge strips vs the clip"), ("P2", "camera and effects"), ("P3", "graphics over speech")):
            G(gid, nm, "WARN", "not measured: " + why)
        skipped.append("P0-P3: " + why + " (give source and speech in the manifest)")
        # without a clip, a flat dark strip with a bright inside is still a finding
        fr = read_gray(a_.film, W0, H0, 4)
        e = 3
        cnt = []
        for i, f in enumerate(fr):
            f = f.astype("float32")
            mid = f[int(H0 * .2):int(H0 * .8), int(W0 * .2):int(W0 * .8)].mean()
            for nm, strip, nxt in (("left", f[int(H0 * .2):int(H0 * .8), :e], f[int(H0 * .2):int(H0 * .8), e:3 * e]), ("right", f[int(H0 * .2):int(H0 * .8), -e:], f[int(H0 * .2):int(H0 * .8), -3 * e:-e])):
                if strip.mean() < cfg["edge_dark"] and strip.std() < 4 and nxt.mean() > cfg["edge_mid_min"] and mid > cfg["edge_mid_min"]:
                    cnt.append((round(i / 4, 1), nm))
        G("P1", "edge strips (no clip)", "WARN" if len(cnt) > 4 else "PASS", ("flat dark strip with a bright inside: %s" % cnt[:6]) if len(cnt) > 4 else "no flat dark strip along the sides (only checked without the clip)", frames=len(cnt))

    # P4 repeats
    rf = cfg["repeat_fps"]
    fp = fingerprints(a_.film, rf)
    flat = fp.reshape(len(fp), -1).std(axis=1) < 6
    mot = np.zeros(len(fp), dtype=bool)
    if len(fp) > 1:
        d = np.abs(np.diff(fp.reshape(len(fp), -1), axis=0)).mean(axis=1)
        mot[1:] = d >= cfg["repeat_move_min"]
        mot[0] = mot[1]
    mot &= ~flat
    Z = np.stack([zn(f) for f in fp])
    rep = repeat_runs(Z, mot, rf, cfg, allow)
    notes = ["%.1f s at %.1f s and at %.1f s" % (r[2], r[0], r[1]) for r in rep]
    if geom:
        # the clip shown again outside the speech, framed like the speech
        t0, t1 = speech
        sv = read_gray(src_path, W0, H0, rf, start=float(m.get("source_start", 0.0)), dur=t1 - t0, fit=m.get("source_fit", "cover")).astype("float32")
        mp0 = mapping(H0, W0, *geom)
        Sz = np.stack([zn(warp(x, mp0)) for x in sv])
        fv = read_gray(a_.film, W0, H0, rf).astype("float32")
        Fz = np.stack([zn(f) for f in fv])
        out_t = [i for i in range(len(fv)) if (i / rf < t0 - 0.2 or i / rf > t1 + 0.2) and mot[min(i, len(mot) - 1)]]
        reuse = [(i / rf) for i in out_t if float((Sz @ Fz[i]).max()) > 0.93]
        if len(reuse) >= int(cfg["repeat_min_s"] * rf):
            notes.append("the clip shows again outside the speech (%d samples, first at %.1f s)" % (len(reuse), reuse[0]))
            rep.append((reuse[0], 0, len(reuse) / rf))
        measured.append("P4 repeats over the whole film at %g fps, and the clip against the film outside the speech" % rf)
    else:
        measured.append("P4 repeats over the whole film at %g fps" % rf)
    G("P4", "repeated footage", "FAIL" if notes else "PASS", ("footage repeats: " + "; ".join(notes[:5])) if notes else "no run of %.1f s repeats elsewhere in the film" % cfg["repeat_min_s"], repeats=len(notes))

    gates.sort(key=lambda g: g["id"])
    report = {"film": os.path.abspath(a_.film), "gates": gates, "measured": measured, "skipped": skipped, "duration": round(dur, 2)}
    report["result"] = "FAIL" if any(g["status"] == "FAIL" for g in gates) else "PASS"
    if a_.out:
        os.makedirs(a_.out, exist_ok=True)
        with open(os.path.join(a_.out, "picture.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    if a_.json:
        print(json.dumps(report, indent=1))
    else:
        print_gates(gates, "picture %s  %dx%d  %.1f s  clip: %s" % (a_.film, W_FILM, H_FILM, dur, "yes" if src_path else "no"))
        for s in skipped:
            print("note: " + s)
    sys.exit(1 if report["result"] == "FAIL" else 0)


if __name__ == "__main__":
    main()
