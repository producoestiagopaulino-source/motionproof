#!/usr/bin/env python3
"""speechlib.py - helpers shared by speech.py, picture.py, frames.py and proof.py. Needs numpy (only the speech
and picture gates do; review.py and the older scripts stay standard-library only).

Manifest (JSON, paths relative to the manifest file) - every key is optional:
  voice         raw voice stem (no music, no effects); lets speech.py subtract the voice from the mix
  voice_start   film time (s) at which sample 0 of the voice stem plays, or "auto" (cross-correlation)
  words         [{"w","s","e"}] or {"words":[...],"voiceStart":s}; s and e are relative to voice_start
  words_absolute  true when s and e are already film seconds
  pauses        [[a,b],...] film seconds; default: found in the voice stem (energy), else gaps between words
  speech        [a,b] film seconds where somebody speaks (default: first to last word)
  cues          JSON with "sfx": [{"t","kind","dur","gainDb"}] and "visual": [{"t","dur","kind","bbox"}] (bbox = x,y,w,h as 0-1)
  source        video the speech picture comes from; source_start = source second shown at speech[0];
                source_fit "cover" (default) or "stretch"
  overlay_zones [[x,y,w,h],...] 0-1 boxes where graphics are always allowed (captions)
  allow_repeat  [[a,b],...] film seconds where repeated footage is on purpose
  script        text file with the spoken words (when there is no words list)
  master_input  the film before mastering: proof.py then runs gain.py (G1, one constant master gain) on the film against it
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import unicodedata

try:
    import numpy as np
except ImportError:                                    # pragma: no cover
    print("error: the speech and picture gates need numpy (pip install numpy)", file=sys.stderr)
    sys.exit(2)

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
SR = 16000


def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def defaults(section, profile=None):
    """data/speech.json[section] overridden by the profile's own object of that name."""
    with open(os.path.join(DATA, "speech.json"), encoding="utf-8") as f:
        d = dict(json.load(f)[section])
    if profile:
        try:
            with open(profile, encoding="utf-8") as f:
                d.update(json.load(f).get(section, {}))
        except (OSError, ValueError) as e:
            die("cannot read profile: %s" % e)
    return d


def load_manifest(path):
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError) as e:
        die("cannot read manifest %s: %s" % (path, e))
    base = os.path.dirname(os.path.abspath(path))
    for k in ("voice", "words", "cues", "source", "script", "master_input"):
        if isinstance(m.get(k), str) and not os.path.isabs(m[k]):
            m[k] = os.path.join(base, m[k])
        if isinstance(m.get(k), str) and not os.path.exists(m[k]):
            die("manifest %s: file not found: %s" % (k, m[k]))
    return m


def run(args):
    r = subprocess.run(args, capture_output=True)
    if r.returncode:
        die("%s failed: %s" % (args[0], r.stderr.decode("utf-8", "replace").strip()[-300:]))
    return r.stdout


def read_audio(path, sr=SR, start=None, dur=None):
    """Mono float32 in -1..1 (decoded by ffmpeg)."""
    a = ["ffmpeg", "-v", "error"]
    if start:
        a += ["-ss", "%.3f" % start]
    if dur:
        a += ["-t", "%.3f" % dur]
    raw = run(a + ["-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"])
    return np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype("float32") / 32768.0


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path], capture_output=True, text=True)
    if r.returncode:
        die("ffprobe cannot read %s" % path)
    return json.loads(r.stdout)


def video_size(path):
    s = next((s for s in probe(path)["streams"] if s.get("codec_type") == "video"), None)
    if not s:
        die("no video stream in " + path)
    return int(s["width"]), int(s["height"])


def read_gray(path, w, h, fps, start=0.0, dur=None, fit="stretch"):
    """uint8 array (n, h, w). fit 'cover' crops the source to the film's aspect instead of stretching it."""
    if fit == "cover":
        vf = "fps=%s,scale=%d:%d:force_original_aspect_ratio=increase:flags=area,crop=%d:%d,format=gray" % (fps, w, h, w, h)
    else:
        vf = "fps=%s,scale=%d:%d:flags=area,format=gray" % (fps, w, h)
    a = ["ffmpeg", "-v", "error"]
    if start:
        a += ["-ss", "%.3f" % max(0.0, start)]
    if dur:
        a += ["-t", "%.3f" % dur]
    raw = run(a + ["-i", path, "-an", "-vf", vf, "-f", "rawvideo", "-"])
    n = len(raw) // (w * h)
    return np.frombuffer(raw[: n * w * h], dtype=np.uint8).reshape(n, h, w)


def load_words(m):
    """[(word, start, end)] in film seconds, or []."""
    p = m.get("words")
    if not p:
        return []
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    items = d.get("words", []) if isinstance(d, dict) else d
    own = d.get("voiceStart", 0.0) if isinstance(d, dict) else 0.0
    vs = m.get("_voice_start")                         # set by speech.py once "auto" is resolved
    if vs is None and isinstance(m.get("voice_start"), (int, float)):
        vs = m["voice_start"]
    off = 0.0 if m.get("words_absolute") else float(own if vs is None else vs)
    return [(str(x.get("w", x.get("word", ""))), off + float(x["s"]), off + float(x["e"])) for x in items]


def load_cues(m):
    """(sfx, visual) lists from the cues file; tolerant of extra keys."""
    p = m.get("cues")
    if not p:
        return [], []
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    sfx = [c for c in (d.get("sfx", []) if isinstance(d, dict) else []) if isinstance(c, dict) and isinstance(c.get("t"), (int, float))]
    vis = [c for c in (d.get("visual", []) if isinstance(d, dict) else []) if isinstance(c, dict) and isinstance(c.get("t"), (int, float))]
    return sfx, vis


def norm_word(w):
    w = unicodedata.normalize("NFKD", w.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in w if not unicodedata.combining(c)))


def words_of(text):
    return [x for x in (norm_word(w) for w in re.split(r"\s+", text)) if x]


def runs(mask, min_len=1):
    """[(i0, i1_exclusive)] of consecutive True values at least min_len long."""
    out, s = [], None
    for i, v in enumerate(list(mask) + [False]):
        if v and s is None:
            s = i
        elif not v and s is not None:
            if i - s >= min_len:
                out.append((s, i))
            s = None
    return out


def db(x, floor=1e-12):
    return 10.0 * np.log10(np.maximum(x, floor))


def win_power(sig, win):
    n = len(sig) // win
    return (sig[: n * win].astype("float64").reshape(n, win) ** 2).mean(axis=1)


def gate(gates, gid, name, status, detail, **measures):
    gates.append({"id": gid, "name": name, "status": status, "detail": detail, "measures": measures})


def print_gates(gates, title):
    print(title)
    for g in gates:
        print("%s %-26s %-4s  %s" % (g["id"], g["name"], g["status"], g["detail"]))
    res = "FAIL" if any(g["status"] == "FAIL" for g in gates) else "PASS"
    print("RESULT " + res)
    return res
