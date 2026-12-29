#!/usr/bin/env python3
"""contrato.py - a requirements contract for a motion film, written BEFORE building it and audited AFTER, in one pass.

Usage:
  python contrato.py --init > contrato.json          a template to fill in (generic, edit every line)
  python contrato.py --list-rules                    the rules a contract can require, and the gate behind each
  python contrato.py contrato.json --lint [film]     check the contract itself (names, times) AND the preflight: code_lint.py on
                                                     'source' (patterns the spans forbid) and asset_probe.py on 'assets'; run it
                                                     before every render (seconds), exit 1 on a forbidden pattern in the code
  python contrato.py contrato.json --lint --final    the same, before the final render: also needs 'preview_approved'
  python contrato.py contrato.json film.mp4 [--manifest speech.json] [--out DIR] [--profile P] [--transcribe] [--no-pack] [--strict]

Why: a film corrected one remark at a time comes back with the rest of the same family of defects (a "no transition in the
speech" fixed as "remove the whip" leaves the wipe, the strip, the vignette). The contract states, per time span, what MAY and
what MAY NOT exist, in the client's words; this script audits all of it at once:
  1. every layer the cues declare (sfx, visual, camera, overlay ...) that is active in each span, classified by family
     (data/contract.json) as forbidden / allowed / unclassified;
  2. a rule x result table: forbidden families (cue scan), the measured rules (speech S0-S9, picture P0-P5, film R1-R7, G1 on
     the span, through speech.py / picture.py / review.py / gain.py), each with its evidence;
  3. the review list: dense frames around every event, entry strips and native crops for what only eyes can judge
     (icons whole, logo whole, contacts, nothing cut) in OUT/pack and OUT/REVISAO.md.
Contract (JSON; paths relative to the file):
  {"title","film","manifest","cues","profile","master_input","source": [code paths],"assets": [reused files],"recipes",
   "brand": id of data/brands.json,"cta": exact text,"assets_none": bool,"end_card": {"start","end"},"preview_approved": str,
   "global": [film rules],
   "spans": [{"name","from","to","kind": "speech"|"graphic","forbid": [families],"require": [rules],"allow": [families],
              "contacts": [...],"crops": [{"name","bbox":[x,y,w,h],"t"}],"strict_kinds": false}]}
What --lint refuses (exit 1): brand missing or unknown; cta empty; source empty; assets empty without "assets_none": true; an
asset that is not on disk; an asset with no line in 'recipes', unless written {"path": "...", "new_use": "<reason>"} (a sound file
needs no recipe, only sound in it); the site or the phone of another brand in 'cta' or 'contacts' (the site in the code too), or
the brand's own in no 'contacts'; the title or a contact left as --init wrote it. With --final, preview_approved empty
(the date and the client's words on the preview, or the approved film whose direction is reused). end_card is optional: the
seconds of the still closing card (review.py --contrato excuses it from R2); a cta too long to read in it is a WARN.
A span of kind "speech" is measured with its [from,to] as the speech window. A rule that cannot be measured (no voice stem, no
clip) is NOT MEASURED, never PASS; a forbidden family needs no measurement to be violated by a declared cue.
Exit: 0 every measured rule holds (items for the eyes are listed), 1 a rule is violated (or, with --strict, WARN / NOT MEASURED),
2 bad usage or an invalid contract.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

from code_lint import load_brands, wrong_sites

HERE = os.path.dirname(os.path.abspath(__file__))
AUDIO = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".opus")
DATA = os.path.join(HERE, "..", "data")
PROFILES = os.path.join(HERE, "..", "profiles")

TEMPLATE = {
    "title": "short name of the film and the platform",
    "brand": "",
    "cta": "",
    "film": "out/film.mp4",
    "manifest": "speech.json",
    "cues": "cues.json",
    "master_input": "out/film-before-master.mp4",
    "source": [],
    "assets": [],
    "assets_none": False,
    "recipes": "",
    "end_card": None,
    "preview_approved": "",
    "global": ["av_parity", "loudness", "ending", "no_dead_air", "no_blips", "first_frame_full", "master_gain_uniform"],
    "spans": [
        {"name": "speech", "from": 6.0, "to": 60.0, "kind": "speech",
         "forbid": ["transition", "wipe", "pageflip", "strip", "bar", "vignette", "whip", "shake", "blur", "flash", "glitch", "punch", "lightband", "sparkle", "impact", "riser", "whoosh"],
         "allow": ["zoom_slow", "fade", "badge", "title", "logo", "soft_sfx"],
         "require": ["voice_original", "music_constant", "no_clicks", "no_dry_cut", "source_whole", "picture_untouched", "entrance_clean", "no_repeat", "cover_ok", "layout_clean", "entries_exits"]},
        {"name": "call to action", "from": 60.0, "to": 70.0, "kind": "graphic",
         "require": ["icons_whole", "logo_whole", "asset_recipe", "text_whole", "layout_clean", "entries_exits", "contacts_present", "nothing_cut"],
         "contacts": ["phone as it must be written", "site as it must be written"],
         "crops": [{"name": "icons", "bbox": [0.1, 0.6, 0.8, 0.15], "t": 66.0}]}
    ]
}


def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def duration(path):
    """Seconds of a media file, or None (no file, not media)."""
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except ValueError:
        return None


def load_json(path, what):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read())                   # bytes: json finds UTF-8 or UTF-16, with or without a BOM (PowerShell 5 writes UTF-16)
    except (OSError, ValueError) as e:
        die("cannot read %s %s: %s" % (what, path, e))


def catalog():
    return load_json(os.path.join(DATA, "contract.json"), "vocabulary")


def sub(script, args):
    r = subprocess.run([sys.executable, os.path.join(HERE, script)] + args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return json.loads(r.stdout), r.returncode, ""
    except ValueError:
        return None, r.returncode or 2, (r.stderr.strip() or r.stdout.strip())[-400:]


def families_of(kind, cat):
    """(picture families, sound families, allowed families) a cue kind belongs to: whole words, optional plural s."""
    k = str(kind or "").lower()
    toks = [t for t in re.split(r"[^a-z0-9]+", k) if t] + [k]
    hit = lambda alt: any(re.fullmatch("(%s)s?" % alt, t) for t in toks)
    pic = {f for f, alt in cat["families"]["picture"].items() if hit(alt)}
    snd = {f for f, alt in cat["families"]["sound"].items() if hit(alt)}
    ok = {f for f, alt in cat["allowed"].items() if hit(alt)}
    return pic, snd, ok


def lint(c, cat, dur=None):
    errs = []
    spans = c.get("spans")
    if not isinstance(spans, list) or not spans:
        return ["spans: at least one span is needed"]
    allfam = set(cat["families"]["picture"]) | set(cat["families"]["sound"])
    seen = set()
    for i, s in enumerate(spans):
        n = s.get("name") if isinstance(s, dict) else None
        tag = "span %s" % (n or i + 1)
        if not isinstance(s, dict) or not n:
            errs.append("span %d: needs a name" % (i + 1))
            continue
        if n in seen:
            errs.append("%s: name repeated" % tag)
        seen.add(n)
        a, b = s.get("from"), s.get("to")
        if not all(isinstance(v, (int, float)) for v in (a, b)) or not 0 <= a < b:
            errs.append("%s: from/to must be seconds with 0 <= from < to" % tag)
        elif dur and b > dur + 0.05:
            errs.append("%s: ends at %.1f s but the film lasts %.1f s" % (tag, b, dur))
        if s.get("kind", "speech") not in ("speech", "graphic"):
            errs.append("%s: kind must be speech or graphic" % tag)
        for f in s.get("forbid", []):
            if f not in allfam:
                errs.append("%s: forbid '%s' is not a family (%s)" % (tag, f, ", ".join(sorted(allfam))))
        for f in s.get("allow", []):
            if f not in cat["allowed"]:
                errs.append("%s: allow '%s' is not known (%s)" % (tag, f, ", ".join(sorted(cat["allowed"]))))
        for r in s.get("require", []):
            rr = cat["rules"].get(r)
            if rr is None:
                errs.append("%s: require '%s' is not a rule (python contrato.py --list-rules)" % (tag, r))
            elif rr["scope"] == "film":
                errs.append("%s: '%s' measures the whole film, put it under global" % (tag, r))
        if "contacts_present" in s.get("require", []) and not s.get("contacts"):
            errs.append("%s: contacts_present needs the list 'contacts' (each contact as it must be written)" % tag)
        for cr in s.get("crops", []):
            if not (isinstance(cr, dict) and cr.get("name") and isinstance(cr.get("bbox"), list) and len(cr["bbox"]) == 4 and isinstance(cr.get("t"), (int, float))):
                errs.append("%s: each crop needs name, bbox [x,y,w,h] and t" % tag)
    ec = c.get("end_card")
    if ec is not None:
        a, b = (ec.get("start"), ec.get("end")) if isinstance(ec, dict) else (None, None)
        if not all(isinstance(v, (int, float)) for v in (a, b)) or not 0 <= a < b:
            errs.append('end_card: write {"start": s, "end": s} in seconds with 0 <= start < end, or remove it')
        elif dur and b > dur + 0.05:
            errs.append("end_card: ends at %.1f s but the film lasts %.1f s" % (b, dur))
        elif not dur:                                     # nothing rendered yet: the closing card says where the film ends, plus its exit
            errs += ["span %s: ends at %.1f s, far past the end_card (%.1f s): fix one of them" % (s.get("name"), s["to"], b)
                     for s in spans if isinstance(s, dict) and isinstance(s.get("to"), (int, float)) and s["to"] > b + 2]
    for r in c.get("global", []):
        rr = cat["rules"].get(r)
        if rr is None:
            errs.append("global: '%s' is not a rule" % r)
        elif rr["scope"] != "film":
            errs.append("global: '%s' belongs to a span (it needs the clip or the voice of that span)" % r)
    return errs


def rel(base, p):
    return p if (not isinstance(p, str) or os.path.isabs(p)) else os.path.join(base, p)


def brand_of(c):
    b = c.get("brand")
    return b if isinstance(b, str) and b in load_brands()["brands"] else None


def gaps(c, final):
    """What the contract must say before any render: [(field, status, what to write)]."""
    out, table, brand = [], load_brands(), brand_of(c)
    add = lambda f, msg, st="FAIL": out.append({"span": "field", "kind": "field", "rule": f, "status": st, "evidence": msg})
    text = lambda k: c[k].strip() if isinstance(c.get(k), str) else ""
    contacts = [str(x) for s in c["spans"] for x in s.get("contacts") or []]
    if text("title") == TEMPLATE["title"]:
        add("title", "still the template text: write the name of the film")
    for x in contacts:
        if any(x in s.get("contacts", []) for s in TEMPLATE["spans"]):
            add("contacts", "still the template text '%s': write the real contact" % x)
    digits = lambda x: re.sub(r"\D", "", x)
    if not brand:
        add("brand", "write one of: %s (outro = work for a client)" % ", ".join(table["brands"]))
    else:
        phone = table["brands"][brand].get("phone")
        for where, txt in [("cta", text("cta"))] + [("contacts", x) for x in contacts]:
            for h in wrong_sites(txt, brand, table):
                add(where, "%s is not the site of %s: write %s" % (h, brand, table["brands"][brand]["site"]))
            for other, o in table["brands"].items() if phone else []:
                if o.get("phone") and o["phone"] != phone and digits(o["phone"])[2:] in digits(txt):   # without the area code: it may be left out
                    add(where, "%s is the phone of %s: write %s" % (o["phone"], other, phone))
        if phone and not any(digits(phone) in digits(x) for x in contacts):
            add("contacts", "no span lists the phone %s: add it to 'contacts' of the call to action" % phone)
        site = table["brands"][brand]["site"]
        if site and not any(re.search(r"(?<![\w@.-])(www\.)?%s(?![\w-])" % re.escape(site), x, re.I) for x in contacts):
            add("contacts", "no span lists the site %s: add it to 'contacts' of the call to action" % site)
    if not text("cta"):
        add("cta", "write the exact text of the call to action")
    if not c.get("source"):
        add("source", "list the code files or folders of the film, or the code is not read")
    if not c.get("assets") and c.get("assets_none") is not True:
        add("assets", 'list the reused files (logo, clips, images), or write "assets_none": true if the film has none')
    if final and not text("preview_approved"):
        add("preview_approved", "write the date and the client's words approving the preview, or the approved film whose direction is reused")
    if not c.get("end_card") and contacts:
        add("end_card", "missing: a span lists contacts, write the seconds of the closing card, or its times are not checked", "WARN")
    if c.get("end_card") and text("cta"):
        need, has = len(re.sub(r"\s", "", text("cta"))) / 15 + 1.5, c["end_card"]["end"] - c["end_card"]["start"]
        if need > has:
            add("cta", "needs %.1f s to be read (characters / 15 + 1.5) and end_card lasts %.1f s: shorten the text" % (need, has), "WARN")
    return out


def show(rows):
    return ["%-6s %-12s %-6s %s" % (r["span"], r["rule"][:40], r["status"], r["evidence"][:900]) for r in rows]


def preflight(c, cbase, out=None):
    """Before any render: the code against the forbidden families of every span, and every reused asset looked at whole.
    Returns the rows. A missing path is an error row, not a silent skip."""
    rows = []
    forbid = sorted({f for s in c.get("spans", []) for f in s.get("forbid", [])})
    src = [rel(cbase, p) for p in c.get("source", []) if isinstance(p, str)]
    if src:
        res = sub("code_lint.py", src + ["--forbid", ",".join(forbid), "--json"] + (["--brand", brand_of(c)] if brand_of(c) else []))
        if res[0] is None:
            rows.append({"span": "code", "kind": "code", "rule": "code_lint", "status": "FAIL", "evidence": "code_lint.py: " + res[2]})
        else:
            by = {}
            for x in res[0]["findings"]:
                by.setdefault((x["check"], x["status"]), []).append("%s:%d %s" % (os.path.basename(x["file"]), x["line"], x["code"][:70]))
            for (chk, st), where in sorted(by.items()):
                rows.append({"span": "code", "kind": "code", "rule": chk, "status": st, "evidence": "%d x: %s" % (len(where), "; ".join(where[:5]))})
            if not by:
                rows.append({"span": "code", "kind": "code", "rule": "code_lint", "status": "PASS", "evidence": "%d files, no forbidden or risky pattern" % res[0]["files"]})
    recipes = rel(cbase, c["recipes"]) if isinstance(c.get("recipes"), str) and os.path.isfile(rel(cbase, c["recipes"])) else None
    for p in c.get("assets", []):
        p, new_use = (p.get("path"), str(p.get("new_use") or "").strip()) if isinstance(p, dict) else (p, "")
        if not isinstance(p, str) or not os.path.isfile(rel(cbase, p)):
            rows.append({"span": "asset", "kind": "asset", "rule": os.path.basename(str(p)), "status": "FAIL", "evidence": "no such file: %s (put the real file there before the code, or fix the path)" % p})
            continue
        ap_ = rel(cbase, p)
        if p.lower().endswith(AUDIO):
            pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "csv=p=0", ap_], capture_output=True, text=True)
            heard, d = pr.stdout.strip(), duration(ap_)
            rows.append({"span": "asset", "kind": "sound", "rule": os.path.basename(ap_), "status": "PASS" if heard else "FAIL",
                         "evidence": "sound %s, %s" % (heard.split()[0], "%.1f s" % d if d else "length unknown") if heard else "no sound in the file: " + pr.stderr.strip()[-200:]})
            continue
        args = [ap_, "--json"] + (["--recipes", recipes] if recipes else []) + (["--out", os.path.join(out, "assets", re.sub(r"[^A-Za-z0-9_.-]+", "_", os.path.basename(ap_)))] if out else [])
        res = sub("asset_probe.py", args)
        if res[0] is None:
            rows.append({"span": "asset", "kind": "asset", "rule": os.path.basename(ap_), "status": "FAIL", "evidence": "asset_probe.py: " + res[2]})
            continue
        r = res[0]
        rec = r.get("recipes")
        ev = ("RECIPE: " + " / ".join(x.strip()[:200] for x in rec)) if rec else (("NEW USE: " + new_use) if new_use else 'NO approved recipe (%s): register its use, or write {"path": "%s", "new_use": "<reason>"}' % (
            "no line names it in " + c["recipes"] if recipes else "'recipes' is empty or not a file", p))
        ev += "; %dx%d %s s, settles at frame %d, alpha %s, audio %s; sheet %s" % (r["size"][0], r["size"][1], r["duration"], r["settle_frame"], r["alpha"], r["audio"], r["sheet"])
        ev += ("; " + " | ".join(r["findings"])) if r["findings"] else ""
        rows.append({"span": "asset", "kind": "asset", "rule": os.path.basename(ap_), "status": "REVIEW" if rec or new_use else "FAIL", "evidence": ev})
    return rows


def span_manifest(path, span, cues, outdir):
    """Absolute copy of the proof manifest with the span as the speech window; returns its path."""
    base = os.path.dirname(os.path.abspath(path))
    m = load_json(path, "manifest")
    for k in ("voice", "words", "cues", "source", "script", "master_input"):
        if isinstance(m.get(k), str):
            m[k] = rel(base, m[k])
    if cues and not m.get("cues"):
        m["cues"] = cues
    m["speech"] = [span["from"], span["to"]]
    out = os.path.join(outdir, re.sub(r"[^A-Za-z0-9_-]+", "_", span["name"]) + ".manifest.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1)
    return out, m


def layers_of(cues_path, lo, hi, sfx_dur):
    """Every cue of every layer of the cues file that is active in [lo, hi]: (layer, cue)."""
    if not cues_path:
        return [], 0
    d = load_json(cues_path, "cues")
    out, total = [], 0
    for layer, items in d.items():
        if not isinstance(items, list):
            continue
        for x in items:
            if not isinstance(x, dict) or not isinstance(x.get("t"), (int, float)):
                continue
            total += 1
            kind = str(x.get("kind", "")).lower()
            dur = x.get("dur") if isinstance(x.get("dur"), (int, float)) else (
                next((d for k, d in sfx_dur.items() if k != "default" and k in kind), sfx_dur["default"]) if layer == "sfx" else 2.0)
            if x["t"] < hi and x["t"] + dur > lo:
                out.append((layer, x))
    return out, total


def gate_row(gids, gates):
    """(status, evidence) of a rule from the gates that measure it."""
    found = [gates[g] for g in gids if g in gates]
    if not found:
        return "NOT MEASURED", "gate %s did not run (the inputs it needs are missing from the manifest)" % "/".join(gids)
    unm = [g for g in found if re.match(r"\s*not (measured|checked)", g["detail"])]
    live = [g for g in found if g not in unm]
    ev = "; ".join("%s %s: %s" % (g["id"], g["status"], g["detail"][:170]) for g in found)
    if any(g["status"] == "FAIL" for g in live):
        return "FAIL", ev
    if not live:
        return "NOT MEASURED", ev
    if any(g["status"] == "WARN" for g in live) or unm:
        return "WARN", ev
    missing = [g for g in gids if g not in gates]
    return "PASS", ev + ("; not run: " + ",".join(missing) if missing else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("contract", nargs="?")
    ap.add_argument("film", nargs="?")
    ap.add_argument("--init", action="store_true")
    ap.add_argument("--list-rules", action="store_true")
    ap.add_argument("--lint", action="store_true")
    ap.add_argument("--final", action="store_true", help="with --lint: the client must have approved the preview")
    ap.add_argument("--manifest")
    ap.add_argument("--cues")
    ap.add_argument("--profile")
    ap.add_argument("--out")
    ap.add_argument("--transcribe", action="store_true")
    ap.add_argument("--no-pack", action="store_true")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    if a.final and not a.lint:
        die("--final goes with --lint")
    cat = catalog()
    if a.init:
        print(json.dumps(TEMPLATE, indent=2, ensure_ascii=False))
        return
    if a.list_rules:
        for k, r in cat["rules"].items():
            print("%-20s %-5s %s" % (k, r["scope"], r.get("text") or ("(eyes) " + r["question"])))
        print("\nforbid families (picture): " + ", ".join(cat["families"]["picture"]))
        print("forbid families (sound):   " + ", ".join(cat["families"]["sound"]))
        print("allow:                     " + ", ".join(cat["allowed"]))
        return
    if not a.contract or not os.path.isfile(a.contract):
        die("usage: contrato.py contrato.json [film.mp4] (or --init, --list-rules)")
    cbase = os.path.dirname(os.path.abspath(a.contract))
    c = load_json(a.contract, "contract")
    film = a.film or (rel(cbase, c["film"]) if c.get("film") else None)
    dur = None
    if film and os.path.isfile(film):
        dur = duration(film)
    elif c.get("master_input") and os.path.isfile(rel(cbase, c["master_input"])):
        dur = duration(rel(cbase, c["master_input"]))
    errs = lint(c, cat, dur)
    if errs:
        for e in errs:
            print("contract: " + e, file=sys.stderr)
        sys.exit(2)
    if a.lint:
        print("contract ok: %d spans, %d film rules%s" % (len(c["spans"]), len(c.get("global", [])), "" if dur is None else ", film %.1f s" % dur))
        prow = gaps(c, a.final) + preflight(c, cbase, a.out or os.path.join(cbase, "preflight"))
        print("\n".join(show(prow)))
        bad = [r for r in prow if r["status"] == "FAIL"]
        print("RESULT " + ("FAIL" if bad else "PASS") + " (preflight)")
        sys.exit(1 if bad else 0)
    if not film or not os.path.isfile(film):
        die("film not found: %s (give it as the second argument or set 'film' in the contract)" % film)
    man = a.manifest or (rel(cbase, c["manifest"]) if c.get("manifest") else None)
    if man and not os.path.isfile(man):
        die("manifest not found: " + man)
    cues = a.cues or (rel(cbase, c["cues"]) if c.get("cues") else None)
    if not cues and man:                                  # the manifest of the proof names the cues too
        mc = load_json(man, "manifest").get("cues")
        cues = rel(os.path.dirname(os.path.abspath(man)), mc) if isinstance(mc, str) else None
    if cues and not os.path.isfile(cues):
        die("cues not found: " + cues)
    out = a.out or os.path.splitext(film)[0] + "-contrato"
    os.makedirs(out, exist_ok=True)
    prof = a.profile or (rel(cbase, c["profile"]) if c.get("profile") else os.path.join(PROFILES, "fala-vertical.json" if man else "default-vertical.json"))
    with open(os.path.join(DATA, "speech.json"), encoding="utf-8") as f:
        sfx_dur = json.load(f)["speech"]["sfx_default_dur_s"]

    rows, layers_out, review_items, errors = [], [], [], []
    add = lambda span, kind, rule, status, ev: rows.append({"span": span, "kind": kind, "rule": rule, "status": status, "evidence": ev})
    pack_cues = {"sfx": [], "visual": []}
    crops, times = [], []

    mi = c.get("master_input")
    if mi is None and man:
        mi = load_json(man, "manifest").get("master_input")
        mi = rel(os.path.dirname(os.path.abspath(man)), mi) if mi else None
    elif mi:
        mi = rel(cbase, mi)
    pre = mi if mi and os.path.isfile(mi) else None   # the film before mastering: the sound gates read it (see below)
    for s in c["spans"]:
        n, lo, hi = s["name"], float(s["from"]), float(s["to"])
        times += [lo, max(lo, hi - 0.1)]
        forbid, allow = s.get("forbid", []), s.get("allow", [])
        req = list(s.get("require", []))
        pic_f = [f for f in forbid if f in cat["families"]["picture"]]
        snd_f = [f for f in forbid if f in cat["families"]["sound"]]
        if s.get("kind", "speech") == "speech":
            if pic_f:
                for r in ("picture_untouched", "no_loose_graphics"):
                    if r not in req:
                        req.append(r)
            if snd_f and "sfx_off_voice" not in req:
                req.append("sfx_off_voice")
        # 1. the layers active in the span
        act, total = layers_of(cues, lo, hi, sfx_dur)
        seen_fam = {}
        for layer, x in act:
            pic, snd, ok = families_of(x.get("kind"), cat)
            fam = sorted(pic | snd)
            bad = [f for f in fam if f in forbid]
            verdict = "FORBIDDEN" if bad else ("allowed" if (ok & set(allow)) else ("family %s not forbidden" % ",".join(fam) if fam else ("allowed (not listed)" if ok else "unclassified")))
            layers_out.append({"span": n, "layer": layer, "kind": x.get("kind"), "t": x["t"], "dur": x.get("dur"), "verdict": verdict})
            for f in bad:
                seen_fam.setdefault(f, []).append("%s '%s' at %.2f s" % (layer, x.get("kind"), x["t"]))
            (pack_cues["sfx"] if layer == "sfx" else pack_cues["visual"]).append(dict(x, kind=x.get("kind") or layer))
            if verdict == "unclassified":
                add(n, "layer", "classify '%s'" % x.get("kind"), "STRICT" if s.get("strict_kinds") else "REVIEW",
                    "%s '%s' at %.2f s is in none of the families: declare it in 'allow' or add its word to data/contract.json" % (layer, x.get("kind"), x["t"]))
        for f in forbid:
            if f in seen_fam:
                add(n, "forbid", f, "FAIL", "; ".join(seen_fam[f][:6]))
            else:
                add(n, "forbid", f, "PASS", "no declared cue of this family among %d layers active in the span (%d cues in the file)%s" % (len(act), total, "" if cues else " - no cues file given, so only the measured rows speak" ))
        # 2. measured rules: run the scripts this span needs
        gates = {}
        need = {g for r in req for g in cat["rules"][r].get("gates", [])}
        if s.get("kind", "speech") == "speech" and man and need:
            mp, mm = span_manifest(man, s, cues, out)
            runs = []
            if any(g.startswith("S") for g in need):
                if mm.get("voice") or mm.get("words"):
                    runs.append(("speech.py", (["--transcribe"] if a.transcribe else [])))
            if any(g.startswith("P") for g in need):
                runs.append(("picture.py", []))
            for script, more in runs:
                # The sound gates measure the music and effects against the voice stem; the master's limiter release and level
                # riding leave tails in the pauses that are not in the mix (real film: S4 +4.1 dB on the master, none on the mix).
                res = sub(script, [pre if (pre and script == "speech.py") else film, "--manifest", mp, "--profile", prof, "--json"] + more)
                if res[0] is None:
                    errors.append("%s on span %s: %s" % (script, n, res[2]))
                    continue
                for g in res[0]["gates"]:
                    gates[g["id"]] = g
        files = ["crops/%s.png" % re.sub(r"[^A-Za-z0-9_-]+", "_", cr["name"]) for cr in s.get("crops", [])]
        for layer, x in act:
            if x.get("bbox"):
                nm = "%s_%.1f" % (x.get("kind", "visual"), x["t"])
                files += ["entries/%s.png" % nm, "crops/%s_mid.png" % nm, "crops/%s_end.png" % nm]
        for r in req:
            rr = cat["rules"][r]
            if rr.get("review"):
                review_items.append({"span": n, "rule": r, "question": rr["question"], "files": files, "contacts": s.get("contacts") if r == "contacts_present" else None})
                add(n, "review", r, "REVIEW", rr["question"] + ("  contacts: " + " | ".join(s["contacts"]) if r == "contacts_present" else ""))
                continue
            if s.get("kind", "speech") != "speech":
                add(n, "require", r, "NOT MEASURED", "the gates behind this rule run on speech spans (kind speech)")
                continue
            st, ev = gate_row(rr["gates"], gates) if man else ("NOT MEASURED", "no manifest: give --manifest (voice, words, source, cues) to measure this")
            if pre and any(g.startswith("S") for g in rr["gates"]):
                ev += "  [S gates read master_input, the film before mastering]"
            add(n, "require", r, st, ev + ("" if r not in ("picture_untouched", "no_loose_graphics", "sfx_off_voice") or r in s.get("require", []) else "  [added by forbid]"))
        for cr in s.get("crops", []):
            crops.append("%s=%s@%s" % (re.sub(r"[^A-Za-z0-9_-]+", "_", cr["name"]), ",".join(str(v) for v in cr["bbox"]), cr["t"]))
    # 3. whole-film rules
    grules = [r for r in c.get("global", [])]
    gg = {}
    need = {g for r in grules for g in cat["rules"][r].get("gates", [])}
    if any(g.startswith("R") for g in need):
        card = os.path.join(out, "end_card.json")         # review.py reads UTF-8 only: hand it the card, not the contract
        if c.get("end_card"):
            with open(card, "w", encoding="utf-8") as f:
                json.dump({"end_card": c["end_card"]}, f)
        res = sub("review.py", [film, "--profile", prof, "--out", os.path.join(out, "review"), "--json"] + (["--first-frame-required"] if "first_frame_full" in grules else [])
                  + (["--contrato", card] if c.get("end_card") else []))
        if res[0] is None:
            errors.append("review.py: " + res[2])
        else:
            gg.update({g["id"]: g for g in res[0]["gates"]})
    if "G1" in need:
        if mi and os.path.isfile(mi):
            res = sub("gain.py", [mi, film, "--json"])
            if res[0] is None:
                errors.append("gain.py: " + res[2])
            else:
                gg.update({g["id"]: g for g in res[0]["gates"]})
    for r in grules:
        st, ev = gate_row(cat["rules"][r]["gates"], gg)
        if r == "master_gain_uniform" and "G1" not in gg:
            ev = "needs master_input (the film before mastering) in the contract or the manifest"
        add("film", "require", r, st, ev)

    prow = preflight(c, cbase, out)
    rows += prow
    for r in prow:
        if r["kind"] == "asset":
            review_items.append({"span": "asset", "rule": "asset_recipe", "question": "Asset %s: %s" % (r["rule"], r["evidence"]), "files": [], "contacts": None})

    # 4. the review pack
    pack = None
    if not a.no_pack:
        cf = os.path.join(out, "cues-in-spans.json")
        with open(cf, "w", encoding="utf-8") as f:
            json.dump(pack_cues, f)
        args = [sys.executable, os.path.join(HERE, "frames.py"), film, "--cues", cf, "--out", os.path.join(out, "pack"), "--times", ",".join("%.2f" % t for t in times)]
        for cr in crops:
            args += ["--crop", cr]
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            errors.append("frames.py: " + (r.stderr.strip() or r.stdout.strip())[-300:])
        else:
            pack = os.path.join(out, "pack")

    bad = [r for r in rows if r["status"] == "FAIL" or (r["status"] == "STRICT")]
    soft = [r for r in rows if r["status"] in ("WARN", "NOT MEASURED")]
    fail = bool(bad or errors or (a.strict and soft))
    result = "FAIL" if fail else "PASS"
    eyes = [r for r in rows if r["status"] == "REVIEW"]
    report = {"contract": os.path.abspath(a.contract), "film": os.path.abspath(film), "result": result, "rows": rows, "layers": layers_out, "review": review_items, "errors": errors, "pack": pack}
    with open(os.path.join(out, "contrato.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, ensure_ascii=False)
    md = ["# Contract: %s" % (c.get("title") or os.path.basename(film)), "", "RESULT **%s** - %d violated, %d not measured or warned, %d for the eyes" % (result, len(bad), len(soft), len(eyes)), "",
          "| span | kind | rule | status | evidence |", "|---|---|---|---|---|"]
    md += ["| %s | %s | %s | %s | %s |" % (r["span"], r["kind"], r["rule"], r["status"], r["evidence"].replace("|", "/")) for r in rows]
    md += ["", "## Layers active in each span", "", "| span | layer | kind | t | verdict |", "|---|---|---|---|---|"]
    md += ["| %s | %s | %s | %.2f | %s |" % (x["span"], x["layer"], x["kind"], x["t"], x["verdict"]) for x in layers_out] or ["| - | no cues file | | | |"]
    if errors:
        md += ["", "## Errors"] + ["- " + e for e in errors]
    with open(os.path.join(out, "contrato.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    rv = ["# Visual review against the contract", "", "One pass, in this order. Say what you SEE in each file in one sentence, then answer the question; any 'no' is a violation.", ""]
    if pack:
        rv += ["Pack: `%s` (REVIEW.md inside explains each folder; frame times of every sheet in index.json)." % pack, ""]
    for it in review_items:
        rv += ["## %s - %s" % (it["span"], it["rule"]), it["question"]] + (["Contacts, exactly: " + " | ".join(it["contacts"])] if it.get("contacts") else [])
        rv += (["Open (in the pack): " + ", ".join(it["files"])] if it.get("files") else ["No crop or entry strip for this span: add 'crops' to the span (bbox and t) so the object is seen at native size."]) + [""]
    rv += ["## Layout checklist (every film, every span)",
           "- First frame: a picture, never black or blank; the last frame leaves by the declared exit.",
           "- Upper-case with accents: the acute, the cedilla and the tail of the Q clear the line above and stay inside their strip (line-height >= 1.12).",
           "- Big numerals and titles: whole while they enter, no piece of a glyph left by a mask or overflow.",
           "- Nothing (post-it, sticker, icon, doodle) sits on a badge, a title, the logo or a date that matters.",
           "- Every text at or above the minimum size of the format, outside the platform margins, on screen long enough to read.",
           "- Every layer enters and leaves by its declared move; no dry cut of a layer, no pop between two frames.",
           "- Reused assets (logo video, clip) follow their approved recipe: no black frame 0, no spin the recipe cuts, no box of their own background.",
           ""]
    rv += ["## Every span", "For each forbidden family of the table above, look at the event sheets of its span: is there anything that moves like it? (a layer the cues do not declare is exactly what this pass is for)", ""]
    with open(os.path.join(out, "REVISAO.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(rv))

    w = max([len(r["span"]) for r in rows] + [4])
    print("contract %s on %s" % (c.get("title") or os.path.basename(a.contract), os.path.basename(film)))
    for r in rows:
        print("%-*s  %-7s %-22s %-12s %s" % (w, r["span"], r["kind"], r["rule"][:22], r["status"], r["evidence"][:200]))
    for e in errors:
        print("ERROR " + e)
    print("%d violated, %d not measured or warned, %d for the eyes: read %s" % (len(bad), len(soft), len(eyes), os.path.join(out, "REVISAO.md")))
    print("report %s" % os.path.join(out, "contrato.md"))
    print("RESULT " + result)
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()
