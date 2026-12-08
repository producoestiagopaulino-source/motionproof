#!/usr/bin/env python3
"""speech.py - sound gates for a film with a person talking (needs numpy; Whisper is optional).

Usage:
  python speech.py film.mp4|mix.wav --manifest speech.json [--profile P.json] [--voice stem.wav] [--voice-start S|auto]
                   [--words words.json] [--cues cues.json] [--transcribe | --hyp words.json] [--lang xx] [--out DIR] [--json]

Why it exists: a loudness meter and a frame review pass a film whose music enters from nowhere in the pauses, whose
impact lands on a word or whose 60 ms kick sits in a pause. Here the voice stem is subtracted from the mix
(residue = mix - gain x voice), so what is left in the pauses is music and effects only, and the rules become numbers.

Gates (FAIL = exit 1; each one says what it measured):
  S0 alignment   the voice stem lines up with the film (correlation of mix and stem over the words)
  S1 bed         residue in the pauses: no more than 3 windows of 100 ms above the bed + 3 dB
  S2 bed level   bed constant (p95 - p5 of the residue in the pauses <= 3 dB) and >= 20 dB under the voice
  S3 steps       no jump above 6 dB between 100 ms windows inside a pause (music "entering from nowhere")
  S4 clicks      no 20 ms window in a pause above the bed + 4 dB (a 60 ms kick that a 50 ms follower flattens)
  S5 cues        strong effects (impact, riser, whoosh...) never start on a word; soft ones stay quiet; no tail cut dry before a word
  S6 under voice residue under the words not above the bed + 9 dB for 0.2 s (an effect covering the voice)
  S7 dry cut     no fall of 15 dB in 40 ms from an effect level, close before a word (a sound that stops from nowhere)
  S9 sync        each strong effect is audible where its cue says and (with cues "visual") has a picture event within 0.1 s; WARN only
  S8 speech      with --transcribe or --hyp: the film's speech matches the words/script (lost words, divergence)
Without --voice the residue is the raw mix (S1-S4, S6, S7 are approximate: breath and room noise count as bed).
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys

from speechlib import (SR, db, defaults, die, gate, load_cues, load_manifest, load_words, norm_word, np, print_gates, read_audio,
                       runs, win_power, words_of)


def find_offset(a, v, sr=SR):
    """Seconds at which v starts inside a: envelope correlation (coarse), then raw samples (fine)."""
    hop = sr // 100
    ea, ev = np.sqrt(win_power(a, hop)), np.sqrt(win_power(v, hop))
    ea, ev = ea - ea.mean(), ev - ev.mean()

    def lag(x, y, limit):
        n = 1 << (len(x) + len(y)).bit_length()
        c = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(y, n)), n)
        return int(np.argmax(c[:limit]))
    coarse = lag(ea, ev, max(1, len(ea))) * hop
    seg = v[: 10 * sr]
    lo = max(0, coarse - 3 * hop)
    part = a[lo: coarse + len(seg) + 3 * hop]
    return (lo + lag(part.astype("float64"), seg.astype("float64"), max(1, 6 * hop))) / sr


def subtract_voice(mix, vv, n=1024, hop=256):
    """(residue, voice as heard in the mix, coherence 0-1, gain dB): the stem is filtered by the average transfer
    function stem -> mix (EQ, compressor curve and level of the voice in the mix), then subtracted. A single gain leaves
    the voice's own spectrum behind and reads as an effect under the words."""
    win = np.hanning(n)
    idx = lambda L: np.arange(n)[None, :] + hop * np.arange(1 + (L - n) // hop)[:, None]
    pad = np.zeros(n + hop)
    mx, vx = np.concatenate([mix, pad]), np.concatenate([vv, pad])
    ix = idx(len(mx))
    X, V = np.fft.rfft(mx[ix] * win, axis=1).astype("complex64"), np.fft.rfft(vx[ix] * win, axis=1).astype("complex64")
    ev = (np.abs(V) ** 2).sum(1)
    evdb = 10 * np.log10(ev + 1e-12)
    use = evdb > np.percentile(evdb, 95) - 25
    if use.sum() < 4:
        die("the voice stem has no speech to match against the mix")
    cross = (np.conj(V[use]) * X[use]).sum(0)
    pv, px = (np.abs(V[use]) ** 2).sum(0), (np.abs(X[use]) ** 2).sum(0)
    H = cross / (pv + 1e-9)
    k = np.ones(9) / 9
    H = np.convolve(H.real, k, "same") + 1j * np.convolve(H.imag, k, "same")
    coh = float((np.abs(cross) ** 2 / (pv * px + 1e-12) * pv).sum() / (pv.sum() + 1e-12))
    band = slice(int(200 * n / SR), int(3000 * n / SR))
    gain = float(20 * np.log10(max(np.median(np.abs(H[band])), 1e-9)))

    def ola(S):
        out = np.zeros(len(mx))
        fr = np.fft.irfft(S, n, axis=1) * win
        for j in range(fr.shape[0]):
            out[j * hop: j * hop + n] += fr[j]
        return out / 1.5
    Vt = V * H[None, :].astype("complex64")
    # level riding after the mix (a limiter, a compressor, loudness normalisation): a gain per ~0.5 s that follows the voice
    cr = np.real(np.conj(Vt) * X).sum(1).astype("float64")
    pw = (np.abs(Vt) ** 2).sum(1).astype("float64")
    box = np.ones(int(0.5 * SR / hop) | 1)
    cs, ps = np.convolve(cr, box, "same"), np.convolve(pw, box, "same")
    a = np.where(ps > 1e-6 * max(ps.max(), 1e-12), cs / np.maximum(ps, 1e-12), 1.0)
    a = np.clip(a, 0.25, 4.0)
    voice = ola(Vt * a[:, None].astype("float32"))[: len(mix)]
    return mix - voice, voice, coh, gain


def compare_transcripts(ref, hyp):
    """(divergence 0-1, lost words) of a hypothesis against the reference word list (accents and case ignored)."""
    ref, hyp = [norm_word(w) for w in ref if norm_word(w)], [norm_word(w) for w in hyp if norm_word(w)]
    sm = difflib.SequenceMatcher(None, ref, hyp, autojunk=False)
    lost = [ref[i] for tag, i1, i2, _, _ in sm.get_opcodes() if tag == "delete" for i in range(i1, i2)]
    return 1.0 - sm.ratio(), lost


def transcribe(a, span, model, lang):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    seg = a[int(span[0] * SR): int(span[1] * SR)]
    segs, _ = WhisperModel(model, device="cpu", compute_type="int8").transcribe(seg, language=lang, vad_filter=False)
    return words_of(" ".join(s.text for s in segs))


def main():
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--manifest")
    pre.add_argument("--profile")
    known, _ = pre.parse_known_args()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("film")
    ap.add_argument("--manifest")
    ap.add_argument("--profile")
    ap.add_argument("--voice")
    ap.add_argument("--voice-start")
    ap.add_argument("--words")
    ap.add_argument("--cues")
    ap.add_argument("--speech", nargs=2, type=float)
    ap.add_argument("--transcribe", action="store_true")
    ap.add_argument("--hyp", help="JSON list of words to use instead of running Whisper")
    ap.add_argument("--lang")
    ap.add_argument("--out")
    ap.add_argument("--json", action="store_true")
    a_ = ap.parse_args()
    if not os.path.isfile(a_.film):
        die("film not found: " + a_.film)
    m = load_manifest(a_.manifest)
    for k in ("voice", "words", "cues"):
        if getattr(a_, k):
            m[k] = getattr(a_, k)
    if a_.voice_start is not None:
        m["voice_start"] = a_.voice_start if a_.voice_start == "auto" else float(a_.voice_start)
    if a_.speech:
        m["speech"] = a_.speech
    cfg = defaults("speech", a_.profile)
    gates, measured, skipped = [], [], []
    mix = read_audio(a_.film)
    dur = len(mix) / SR
    G = lambda *x, **k: gate(gates, *x, **k)

    # ---- voice stem, offset, gain
    v = read_audio(m["voice"]) if m.get("voice") else None
    v0 = m.get("voice_start")
    if v0 is None and m.get("words"):
        with open(m["words"], encoding="utf-8") as f:
            d = json.load(f)
        v0 = d.get("voiceStart") if isinstance(d, dict) else None
    if v is not None and (v0 == "auto" or v0 is None):
        v0 = find_offset(mix, v)
        measured.append("voice offset found by correlation: %.3f s" % v0)
    v0 = float(v0) if v0 is not None else 0.0
    m["_voice_start"] = v0
    words = load_words(m)
    sfx, vis_cues = load_cues(m)

    resid = mix.astype("float64")
    voiced_t = []                                          # [(a, b)] film seconds where the person talks (sentences)
    vv = None
    if v is not None:
        i0 = int(round(v0 * SR))
        vv = np.zeros(len(mix), dtype="float64")
        n = min(len(v), len(mix) - i0)
        if n <= 0:
            die("voice stem starts after the end of the film (voice_start %.2f)" % v0)
        vv[i0: i0 + n] = v[:n]
        e20 = db(win_power(vv[i0:i0 + n], SR // 50))
        vad = e20 > (np.percentile(e20, 95) + cfg["vad_rel_db"])
        resid, vvg, corr, gdb = subtract_voice(mix.astype("float64"), vv)
        st = "PASS" if corr >= 0.5 else ("WARN" if corr >= 0.25 else "FAIL")
        G("S0", "voice alignment", st, "voice stem at %.3f s, level in the mix %+.1f dB, coherence %.2f%s" % (v0, gdb, corr, "" if st == "PASS" else " (the stem does not line up: give voice_start or --voice-start auto)"),
          voice_start=round(v0, 3), gain_db=round(gdb, 2), coherence=round(corr, 3))
        for s, e in runs(vad, 1):
            voiced_t.append((v0 + s * 0.02, v0 + e * 0.02))
        merged = []
        for s, e in voiced_t:
            if merged and s - merged[-1][1] < cfg["pause_min_s"]:
                merged[-1] = (merged[-1][0], e)
            else:
                merged.append((s, e))
        voiced_t = merged
        measured.append("residue = mix minus the voice stem filtered by its transfer function (%+.1f dB)" % gdb)
    else:
        vvg = None
        skipped.append("no voice stem: residue is the raw mix, so S1-S4, S6, S7 are approximate")
        if words:
            voiced_t = [(s, e) for _, s, e in words]
            merged = []
            for s, e in voiced_t:
                if merged and s - merged[-1][1] < cfg["pause_min_s"]:
                    merged[-1] = (merged[-1][0], e)
                else:
                    merged.append((s, e))
            voiced_t = merged
    if not voiced_t:
        die("cannot tell where the person talks: give --voice or --words")

    # ---- pauses
    if m.get("pauses"):
        pauses = [(float(x), float(y)) for x, y in m["pauses"]]
    elif words:                                            # a word list outranks the energy detector (breaths, mouth clicks)
        ws = sorted(words, key=lambda x: x[1])
        pauses = [(ws[k][2] + cfg["pause_trim_s"], ws[k + 1][1] - cfg["pause_trim_s"]) for k in range(len(ws) - 1) if ws[k + 1][1] - ws[k][2] >= cfg["pause_min_s"]]
    else:
        pauses = [(voiced_t[k][1] + cfg["pause_trim_s"], voiced_t[k + 1][0] - cfg["pause_trim_s"]) for k in range(len(voiced_t) - 1)
                  if voiced_t[k + 1][0] - voiced_t[k][1] >= cfg["pause_min_s"]]
    pauses = [(x, y) for x, y in pauses if y - x > 0.1]
    speech = tuple(m["speech"]) if m.get("speech") else (voiced_t[0][0], voiced_t[-1][1])
    onsets = sorted([s for _, s, _ in words] or [s for s, _ in voiced_t])

    H1, H2 = SR // 10, SR // 50
    # min(residue, mix): when the mix is quieter than the stem (a mouth click or breath the mix removed), the subtraction
    # would leave the stem's negative image; nothing was added there, so it must not count as an effect
    r100, r20 = np.minimum(db(win_power(resid, H1)), db(win_power(mix, H1))), np.minimum(db(win_power(resid, H2)), db(win_power(mix, H2)))
    inside = lambda i, h, spans: any(x <= i * h and (i + 1) * h <= y for x, y in spans)
    pw = [i for i in range(len(r100)) if inside(i, 0.1, pauses)]
    if len(pw) < 5:
        skipped.append("S1-S4: fewer than 0.5 s of pause in the speech (nothing to measure)")
        bed = None
    else:
        bed = float(np.median(r100[pw]))
    voice_db = None
    if vvg is not None:
        vpow = db(win_power(vvg, H1))
        vi = [i for i in range(len(vpow)) if any(x + 0.05 <= i * 0.1 and (i + 1) * 0.1 <= y - 0.05 for x, y in voiced_t)]
        voice_db = float(db(np.mean(10 ** (vpow[vi] / 10)))) if vi else None      # RMS of the voiced windows (active speech level)
    else:
        mp = db(win_power(mix, H1))
        vi = [i for i in range(len(mp)) if any(x + 0.05 <= i * 0.1 and (i + 1) * 0.1 <= y - 0.05 for x, y in voiced_t)]
        voice_db = float(db(np.mean(10 ** (mp[vi] / 10)))) if vi else None

    if bed is not None:
        # S1
        up = [(round(i * 0.1, 1), round(float(r100[i] - bed), 1)) for i in pw if r100[i] - bed > cfg["bed_rise_db"]]
        G("S1", "bed in pauses", "FAIL" if len(up) > cfg["bed_rise_max_windows"] else "PASS",
          "%d pauses (%.1f s); bed %.1f dBFS; %d windows above +%.0f dB%s" % (len(pauses), len(pw) / 10, bed, len(up), cfg["bed_rise_db"], (" at " + ", ".join("%.1fs(+%.1f)" % x for x in up[:6])) if up else ""),
          bed_db=round(bed, 1), windows_above=len(up), pause_seconds=round(len(pw) / 10, 1))
        # S2
        ps = r100[pw]
        var = float(np.percentile(ps, 95) - np.percentile(ps, 5))
        marg = None if voice_db is None else voice_db - bed
        bad = []
        if len(pw) >= 20 and var > cfg["bed_var_db"]:
            bad.append("bed varies %.1f dB between pauses (limit %.0f)" % (var, cfg["bed_var_db"]))
        if marg is not None and marg < cfg["bed_margin_db"]:
            bad.append("voice only %.1f dB over the bed (needs %.0f)" % (marg, cfg["bed_margin_db"]))
        # few pause windows: the variation cannot be judged, but a number over the limit must not read as PASS
        few = len(pw) < 20 and var > cfg["bed_var_db"]
        st2 = "FAIL" if bad else ("WARN" if few else "PASS")
        txt2 = "; ".join(bad) if bad else "bed varies %.1f dB (limit %.0f)%s; voice %s dBFS, margin %s dB (needs %.0f)" % (var, cfg["bed_var_db"], (", only %.1f s of pause, under the 2.0 s needed to judge it" % (len(pw) / 10)) if few else "", "?" if voice_db is None else "%.1f" % voice_db, "?" if marg is None else "%.1f" % marg, cfg["bed_margin_db"])
        G("S2", "bed level", st2, txt2,
          bed_variation_db=round(var, 1), voice_db=None if voice_db is None else round(voice_db, 1), margin_db=None if marg is None else round(marg, 1))
        # S3
        pws = set(pw)
        steps = [(round(i * 0.1, 1), round(float(r100[i] - r100[i - 1]), 1)) for i in pw if i - 1 in pws and abs(r100[i] - r100[i - 1]) > cfg["step_db"]]
        G("S3", "steps in pauses", "FAIL" if steps else "PASS", ("jumps over %.0f dB in 100 ms: %s" % (cfg["step_db"], ", ".join("%.1fs(%+.1f)" % x for x in steps[:6]))) if steps else "no jump over %.0f dB in 100 ms inside the pauses" % cfg["step_db"], jumps=len(steps))
        # S4
        pw20 = [i for i in range(len(r20)) if inside(i, 0.02, pauses)]
        clk = [(round(i * 0.02, 2), round(float(r20[i] - bed), 1)) for i in pw20 if r20[i] - bed > cfg["click_db"]]
        G("S4", "clicks in pauses", "FAIL" if clk else "PASS", ("20 ms windows over the bed + %.0f dB: %s" % (cfg["click_db"], ", ".join("%.2fs(+%.1f)" % x for x in clk[:8]))) if clk else "%d windows of 20 ms, none over the bed + %.0f dB" % (len(pw20), cfg["click_db"]), clicks=len(clk))
        measured += ["S1-S4 over %.1f s of pause" % (len(pw) / 10)]

        # S6 under the words (strictly inside the speech, away from the pause edges)
        ww = [i for i in range(len(r100)) if any(x + 0.1 <= i * 0.1 and (i + 1) * 0.1 <= y - 0.1 for x, y in voiced_t) and speech[0] <= i * 0.1 <= speech[1]]
        over = np.zeros(len(r100), dtype=bool)
        for i in ww:
            over[i] = r100[i] - bed > cfg["voice_resid_db"]
        hits = [(round(s * 0.1, 1), round((e - s) * 0.1, 1), round(float(r100[s:e].max() - bed), 1)) for s, e in runs(over, int(round(cfg["voice_resid_min_s"] * 10)))]
        G("S6", "effect under the voice", "FAIL" if hits else "PASS",
          ("residue above the bed + %.0f dB under the words at %s" % (cfg["voice_resid_db"], ", ".join("%.1fs(%.1fs, +%.1f)" % x for x in hits[:6]))) if hits else "nothing above the bed + %.0f dB for %.1f s under the words (%d windows)" % (cfg["voice_resid_db"], cfg["voice_resid_min_s"], len(ww)), events=len(hits))
        # S7
        cuts = []
        thr = bed + 10
        for i in range(2, len(r20)):
            t = i * 0.02
            if speech[0] - 0.5 <= t <= speech[1] + 0.5 and r20[i - 2] > thr and r20[i - 2] - r20[i] >= cfg["cut_drop_db"]:
                nxt = [o for o in onsets if 0 <= o - t <= cfg["cut_near_word_s"]]
                if nxt and (not cuts or t - cuts[-1][0] > 0.2):
                    cuts.append((round(t, 2), round(float(r20[i - 2] - r20[i]), 1), round(nxt[0] - t, 2)))
        G("S7", "dry cut before a word", "FAIL" if cuts else "PASS", ("sound stops dead %s: " % "(time, drop dB, s to the next word)") + ", ".join(str(c) for c in cuts[:6]) if cuts else "no %.0f dB fall in 40 ms within %.2f s before a word" % (cfg["cut_drop_db"], cfg["cut_near_word_s"]), cuts=len(cuts))
    else:
        for gid, nm in (("S1", "bed in pauses"), ("S2", "bed level"), ("S3", "steps in pauses"), ("S4", "clicks in pauses"), ("S6", "effect under the voice"), ("S7", "dry cut before a word")):
            G(gid, nm, "WARN", "not measured: no pause long enough in the speech")

    # S5 cues
    if sfx:
        strong = re.compile(cfg["strong_sfx"], re.I)
        d0 = cfg["sfx_default_dur_s"]
        bad, warn = [], []
        for c in sfx:
            kind = str(c.get("kind", ""))
            t = float(c["t"])
            if not (speech[0] - 0.05 <= t <= speech[1] + 0.05):
                continue
            dur_ = float(c.get("dur") or next((d for k, d in d0.items() if k != "default" and k in kind.lower()), d0["default"]))
            on_voice = any(x <= t <= y - cfg["sfx_onset_tol_s"] for x, y in voiced_t)
            if strong.search(kind):
                if on_voice:
                    bad.append("%s at %.2fs lands on the voice" % (kind, t))
                else:
                    nxt = [x for x, _ in voiced_t if x > t]
                    if nxt and t + dur_ > nxt[0] + 0.05:
                        warn.append("%s at %.2fs (%.1fs) runs into the next words at %.2fs" % (kind, t, dur_, nxt[0]))
                    if nxt and 0 <= nxt[0] - (t + dur_) < cfg["sfx_tail_gap_s"]:
                        warn.append("%s at %.2fs ends %.0f ms before a word (a tail cut short sounds dry)" % (kind, t, 1000 * (nxt[0] - t - dur_)))
            elif on_voice and c.get("gainDb") is not None and float(c["gainDb"]) > cfg["soft_sfx_max_db"]:
                bad.append("%s at %.2fs on the voice at %.0f dB (limit %.0f)" % (kind, t, float(c["gainDb"]), cfg["soft_sfx_max_db"]))
        G("S5", "effects vs the voice", "FAIL" if bad else "WARN" if warn else "PASS", "; ".join((bad + warn)[:6]) if (bad or warn) else "%d cues inside the speech, none strong on a word" % sum(1 for c in sfx if speech[0] <= c["t"] <= speech[1]), failed=len(bad), warned=len(warn))
        measured.append("S5 over %d effect cues" % len(sfx))
    else:
        skipped.append("S5: no effect cues (give a cues file with \"sfx\")")

    # S9 sound and picture: each strong effect has a motion beside it, and is audible where the cue says
    if sfx and bed is not None:
        strong = re.compile(cfg["strong_sfx"], re.I)
        notes = []
        for c in sfx:
            if not strong.search(str(c.get("kind", ""))):
                continue
            t = float(c["t"])
            if vis_cues and not any(abs(float(x["t"]) - t) <= cfg["sync_tol_s"] for x in vis_cues):
                notes.append("%s at %.2fs has no picture event within %.2f s" % (c.get("kind"), t, cfg["sync_tol_s"]))
            i0_, i1_ = int(max(0, t - cfg["sync_tol_s"]) / 0.02), int((t + cfg["sync_tol_s"] + 0.1) / 0.02)
            if i1_ <= len(r20) and r20[i0_:i1_].max() - bed < 6.0:
                notes.append("%s at %.2fs is not audible in the mix (residue %.1f dB over the bed)" % (c.get("kind"), t, float(r20[i0_:i1_].max() - bed)))
        G("S9", "sound vs picture", "WARN" if notes else "PASS", "; ".join(notes[:6]) if notes else "every strong effect is audible where its cue says%s" % (" and has a picture event beside it" if vis_cues else " (no picture events to pair with)"), unsynced=len(notes))
    # S8
    ref = [norm_word(w) for w, _, _ in words] if words else words_of(open(m["script"], encoding="utf-8").read()) if m.get("script") else []
    hyp = None
    if a_.hyp:
        hyp = [norm_word(x) for x in json.load(open(a_.hyp, encoding="utf-8"))]
    elif a_.transcribe:
        hyp = transcribe(mix, speech, cfg["whisper_model"], a_.lang or m.get("language"))
        if hyp is None:
            G("S8", "speech intact", "WARN", "not checked: faster-whisper is not installed (pip install faster-whisper)")
    if hyp is not None:
        if not ref:
            G("S8", "speech intact", "WARN", "not checked: no words list or script to compare with")
        else:
            div, lost = compare_transcripts(ref, hyp)
            G("S8", "speech intact", "FAIL" if (div > cfg["whisper_max_div"] or len(lost) > cfg["whisper_max_lost"]) else "PASS",
              "%d words in the script, %.1f%% divergence (limit %.0f%%), %d lost: %s" % (len(ref), 100 * div, 100 * cfg["whisper_max_div"], len(lost), ", ".join(lost[:10])), divergence=round(div, 3), lost=len(lost))
    elif not a_.transcribe:
        skipped.append("S8: speech not transcribed (add --transcribe)")

    gates.sort(key=lambda g: g["id"])
    report = {"film": os.path.abspath(a_.film), "gates": gates, "measured": measured, "skipped": skipped, "duration": round(dur, 2),
              "pauses": [(round(x, 2), round(y, 2)) for x, y in pauses], "speech": [round(x, 2) for x in speech]}
    report["result"] = "FAIL" if any(g["status"] == "FAIL" for g in gates) else "PASS"
    if a_.out:
        os.makedirs(a_.out, exist_ok=True)
        with open(os.path.join(a_.out, "speech.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    if a_.json:
        print(json.dumps(report, indent=1))
    else:
        print_gates(gates, "speech %s  %.1f s  voice stem: %s" % (a_.film, dur, "yes" if v is not None else "no"))
        for s in skipped:
            print("note: " + s)
    sys.exit(1 if report["result"] == "FAIL" else 0)


if __name__ == "__main__":
    main()
