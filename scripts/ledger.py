#!/usr/bin/env python3
"""ledger.py - remember what each film was made of, and refuse to make the same film twice.

Usage:
  python ledger.py check   --brand B [--concept X --opening X --transition X --camera X --type X --palette X --texture X --track X --exit X --message X]
  python ledger.py add     --brand B --film NAME [same axes]           (runs check first; --force records a repeat on purpose; --note keeps the detail)
  python ledger.py verdict --film NAME --verdict approved|rejected [--note "what the viewer said"]
  python ledger.py list    [--brand B] [--last 10]
  python ledger.py suggest [--brand B]                                 (values not used yet, per axis)
Ledger file: --ledger PATH, else $MOTIONPROOF_LEDGER, else ./motion-ledger.jsonl (one JSON object per line; keep it in the project).

A combination is REJECTED (exit 1) when, against films of the same brand:
  1. the track equals one of the last 3 films' tracks;
  2. the concept, the message or the exit equals the last film's;
  3. half or more of the filled axes equal any of the last 5 films;
  4. half or more of the filled axes equal any film with verdict "rejected" (ever, any brand).
Every axis but the track takes a label of data/vocabulary.json (another value is refused, exit 2: put the detail in --note, or
add the label to that file). Older lines may hold free text: "label: detail" and "label (detail)" count as the label, a track
by its catalogue id (mx_196-lojas is mx_196), a brand with or without "projectx-" (projectx-sistemas is sistemas); what still cannot be compared is listed to compare by hand.
Exit: 0 ok, 1 rejected, 2 bad usage.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys

AXES = ["concept", "opening", "transition", "camera", "type", "palette", "texture", "track", "exit", "message"]
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "vocabulary.json"), encoding="utf-8") as _f:
    VOCAB = json.load(_f)


def norm(v):
    return (v or "").strip().lower()


def canon(axis, v):
    """The value two films are compared by: the vocabulary label a line starts with, the catalogue id of a track, else the text."""
    v = norm(v)
    if axis == "track":
        m = re.match(r"[a-z]+_?\d+(?![a-z0-9])", v)
        return m.group(0) if m else v
    return next((w for w in VOCAB.get(axis, []) if re.match(re.escape(w) + r"\s*([:(,;]|$)", v)), v)


def by_hand(rows, cand):
    """Axes of the films `check` looks at whose old value is missing or outside the vocabulary: equality proves nothing there."""
    mine = of_brand(rows, cand.get("brand"))[-5:]
    out = []
    for r in mine + [r for r in rows if r.get("verdict") == "rejected" and r not in mine]:
        ax = ["%s '%s'" % (k, r[k]) if r.get(k) else k + " not recorded" for k in AXES
              if cand.get(k) and VOCAB.get(k) and canon(k, r.get(k)) not in VOCAB[k]]
        if ax:
            out.append("%s: %s" % (r.get("film"), "; ".join(ax)))
    return out


def brand_key(b):
    return norm(b).removeprefix("projectx-")          # the contract writes projectx-sistemas, older lines sistemas


def of_brand(rows, brand):
    return sorted((r for r in rows if brand_key(r.get("brand")) == brand_key(brand)), key=lambda r: r.get("date") or "")


def read(path):
    rows = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    print("warn: %s line %d is not JSON, skipped" % (path, i), file=sys.stderr)
    return rows


def write(path, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def overlap(a, b):
    filled = [k for k in AXES if norm(a.get(k))]
    if not filled:
        return 0.0, []
    same = [k for k in filled if canon(k, a.get(k)) == canon(k, b.get(k))]
    return len(same) / len(filled), same


def check(rows, cand):
    """-> list of reasons (empty = accepted)."""
    mine = of_brand(rows, cand.get("brand"))
    why = []
    t = canon("track", cand.get("track"))
    if t:
        for r in mine[-3:]:
            if canon("track", r.get("track")) == t:
                why.append("track '%s' was used by %s (one of the last 3)" % (cand["track"], r.get("film")))
                break
    if mine:
        last = mine[-1]
        for k in ("concept", "message", "exit"):
            if cand.get(k) and canon(k, cand[k]) == canon(k, last.get(k)):
                why.append("%s '%s' repeats the last film (%s)" % (k, cand[k], last.get("film")))
    for r in mine[-5:]:
        share, same = overlap(cand, r)
        if share >= 0.5:
            why.append("%.0f%% of the axes repeat %s: %s" % (share * 100, r.get("film"), ", ".join(same)))
    for r in rows:
        if r.get("verdict") == "rejected":
            share, same = overlap(cand, r)
            if share >= 0.5:
                why.append("%.0f%% of the axes match rejected film %s (%s)%s" % (share * 100, r.get("film"), ", ".join(same),
                           ": " + r["note"] if r.get("note") else ""))
    return why


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "add", "verdict", "list", "suggest"])
    ap.add_argument("--ledger", default=os.environ.get("MOTIONPROOF_LEDGER", "motion-ledger.jsonl"))
    ap.add_argument("--brand")
    ap.add_argument("--film")
    ap.add_argument("--verdict", choices=["approved", "rejected"])
    ap.add_argument("--note")
    ap.add_argument("--last", type=int, default=10)
    ap.add_argument("--force", action="store_true")
    for k in AXES:
        ap.add_argument("--" + k)
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    rows = read(a.ledger)
    cand = {k: getattr(a, k) for k in AXES if getattr(a, k)}

    if a.cmd in ("check", "add"):
        if not a.brand:
            print("error: --brand is required", file=sys.stderr); sys.exit(2)
        cand["brand"] = a.brand
        if len(cand) < 3:
            print("error: give at least two axes (e.g. --concept and --track)", file=sys.stderr); sys.exit(2)
        bad = [k for k in AXES if cand.get(k) and VOCAB.get(k) and norm(cand[k]) not in VOCAB[k]]
        for k in bad:
            print("error: --%s '%s' is not in data/vocabulary.json (detail goes in --note). Accepted: %s" % (k, cand[k], ", ".join(VOCAB[k])), file=sys.stderr)
        if bad:
            sys.exit(2)
        why, hand, mine = check(rows, cand), by_hand(rows, cand), of_brand(rows, a.brand)
        for w in why:
            print("REPEAT  " + w)
        for h in hand:
            print("BY HAND old line outside the vocabulary, compare it yourself: " + h)
        open_ = [r.get("film") or "?" for r in mine if not r.get("verdict")]
        if open_:
            print("NOTE    %d film(s) of %s without a verdict (a rejection only blocks once recorded: ledger.py verdict): %s" % (len(open_), a.brand, ", ".join(open_[-5:])))
        if a.cmd == "check" or (why and not a.force):
            print("REJECTED" if why else "NO HISTORY: no film of brand '%s' in %s, so nothing was compared. Brands there: %s"
                  % (a.brand, a.ledger, ", ".join(sorted({r.get("brand") or "?" for r in rows})) or "none") if not mine else "NOT PROVEN: no repeat among the values that could be compared; %d film(s) to compare by hand" % len(hand) if hand else "OK: nothing repeats")
            sys.exit(1 if why else 0)
        if not a.film:
            print("error: add needs --film", file=sys.stderr); sys.exit(2)
        if any(r.get("film") == a.film for r in rows):
            print("error: film '%s' is already in the ledger" % a.film, file=sys.stderr); sys.exit(2)
        cand.update(film=a.film, date=datetime.date.today().isoformat(), forced=bool(why) or None, detail=a.note)
        rows.append({k: v for k, v in cand.items() if v is not None})
        write(a.ledger, rows)
        print("recorded %s in %s%s" % (a.film, a.ledger, " (repeat forced)" if why else ""))
    elif a.cmd == "verdict":
        if not a.film or not a.verdict:
            print("error: verdict needs --film and --verdict", file=sys.stderr); sys.exit(2)
        hit = [r for r in rows if r.get("film") == a.film]
        if not hit:
            print("error: film '%s' not in the ledger" % a.film, file=sys.stderr); sys.exit(2)
        hit[0]["verdict"] = a.verdict
        if a.note:
            hit[0]["note"] = a.note
        write(a.ledger, rows)
        print("%s: %s" % (a.film, a.verdict))
    elif a.cmd == "list":
        sel = (of_brand(rows, a.brand) if a.brand else rows)[-a.last:]
        for r in sel:
            print("%s  %-18s %-10s %s" % (r.get("date", "?"), r.get("film"), r.get("verdict", "-"), "  ".join("%s=%s" % (k, r[k]) for k in AXES if r.get(k))))
        if not sel:
            print("ledger empty")
    else:
        mine = of_brand(rows, a.brand) if a.brand else rows
        for k in AXES:
            used = {canon(k, r.get(k)) for r in mine if r.get(k)}
            free = [v for v in VOCAB.get(k, []) if v not in used]
            print("%-11s used: %s" % (k, ", ".join(sorted(used)) or "-"))
            print("%-11s free: %s" % ("", ", ".join(free) or ("(free text: the id of the track)" if k == "track" else "(all used: add a label to data/vocabulary.json)")))


if __name__ == "__main__":
    main()
