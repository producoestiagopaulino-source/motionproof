# The requirements contract (`contrato.py`)

A film corrected one remark at a time comes back with the rest of the same family of defects. "No transition in the speech" gets fixed as "remove the whip", and the wipe, the strip, the vignette and the progress bar stay. The remedy is to write the rule once, in the client's words, before any code, and to audit everything against it in one pass.

## Workflow
1. **Write the contract first** (step 1b of the skill, before the storyboard). `python scripts/contrato.py --init > contrato.json` gives a template; every line is yours to change. One span per stretch of the film with its own rules; `--list-rules` shows the rules and the gate behind each.
2. **Lint it and preflight the code and the assets**: `python scripts/contrato.py contrato.json --lint [film]`. Unknown family or rule names, a span that ends after the film, a film-wide rule inside a span, `contacts_present` without the list of contacts: exit 2 with every reason. With `"source"` (code folders) it runs `code_lint.py` against the families the spans forbid (scaleX on a strip = wipe, rotateX = pageflip, `<Sparkle/>` = sparkle, a jitter = shake, `@remotion/transitions` = transition: FAIL) plus the layout checks (line-height under 1.12 with upper-case accents FAILS; overflow hidden by a big title, a video without trim: WARN). With `"assets"` (every reused file: logo animation, clip, image) it runs `asset_probe.py` on each: blank frames, where its own animation settles, alpha, sound, a sheet of the whole asset, and the approved recipe from `"recipes"`. Seconds, no render. Run it after every code change.
3. **Reuse = copy the approved recipe.** An asset used in an approved film is used the same way (trim, freeze, fade, mask, alpha, audio) unless the contract says otherwise; a new use is a new recipe, checked on the asset sheet frame by frame (first, last, the settle frame) and registered after approval. Inventing a recipe for a known asset (a raw logo video with its black frame 0 and its coin spin) is what broke a reviewed film.
4. **Stills before the render**: `node scripts/stills.mjs src/index.ts <Comp> --out qa/stills --cues cues.json --contract contrato.json` (Remotion; one bundle, one browser: about 15 s for a handful of frames) renders frame 0, the last frame, every cue -1/0/+2/+6 frames and every span edge, and a sheet. Run the layout checklist below on it, and give the sheet and the code to an independent reviewer now, not after the final render. Fix everything they find in one pass. Then show the client 3 stills and 6 s with sound and write their words in `preview_approved`; `--lint --final` fails without it.
5. **Audit the build against it once**, before building the rest: read the code for every overlay, camera move, effect and sound that is active in each span and strike what the contract forbids. The whole family leaves together, not the one item that was named.
6. **Declare the layers in the cues file** (`sfx`, `visual`, `camera`, `overlay`: any list of `{"t","dur","kind","bbox"}`): the audit can only see what is declared, and it tells you what it could not classify.
7. **Run the audit**: `python scripts/contrato.py contrato.json film.mp4 [--manifest speech.json] [--transcribe]`. Exit 1 on any violated rule.
8. **One visual pass** from `OUT/REVISAO.md`: the pack (`OUT/pack`) holds dense frames around every event in every span, entry strips and native-size crops of what only eyes can judge. Every "no" is a violation. Show the film only after this pass.

## The contract file
```json
{"title": "...", "film": "out/film.mp4", "manifest": "speech.json", "cues": "cues.json", "master_input": "out/film-before-master.mp4",
 "global": ["av_parity", "loudness", "ending", "master_gain_uniform"],
 "spans": [
   {"name": "speech", "from": 6.0, "to": 60.0, "kind": "speech",
    "forbid": ["transition", "wipe", "strip", "bar", "vignette", "whip", "shake", "blur", "flash", "punch", "lightband", "impact", "riser", "whoosh"],
    "allow": ["zoom_slow", "fade", "badge", "title", "logo", "soft_sfx"],
    "require": ["voice_original", "music_constant", "no_clicks", "no_dry_cut", "source_whole", "no_repeat", "entrance_clean", "cover_ok"]},
   {"name": "call to action", "from": 60.0, "to": 70.0, "kind": "graphic",
    "require": ["icons_whole", "logo_whole", "contacts_present"], "contacts": ["as they must be written"],
    "crops": [{"name": "icons", "bbox": [0.1, 0.6, 0.8, 0.15], "t": 66.0}]}]}
```
Paths are relative to the contract file. A `speech` span is measured with its `[from, to]` as the speech window (speech.py and picture.py run once per span, on a copy of the manifest); a `graphic` span is audited from the cues and left to the eyes.

## Layout checklist (stills and the final pack)
Every film, every span; each item failed a reviewed film that passed every measured gate:
- frame 0 is a picture (never black, never blank) and the last frame leaves by the declared exit;
- upper-case with accents: the acute, the cedilla and the tail of the Q clear the line above and stay inside their strip (line-height 1.12 or more);
- big numerals and titles are whole while they enter: no piece of a glyph left by a mask or an overflow;
- nothing (post-it, sticker, icon, doodle) sits on a badge, a title, the logo or a date that matters;
- every text is at or above the format minimum, outside the platform margins, on screen long enough to read;
- every layer enters and leaves by its declared move (fade by default): no dry cut, no pop between two frames;
- reused assets follow their approved recipe: no black frame 0, none of the asset's own animation the recipe cuts, no box of its own background.

## One command for the chain
`python scripts/pipeline.py pipeline.json` runs preflight -> stills -> mix (`mixvoice.py`) -> 6 s preview with sound (stop: show it) -> approval (`--lint --final`) -> half-size draft -> `review.py` -> final render -> master -> contract, skipping every step whose command and inputs did not change, and prints the seconds of each step (also in `pipeline-times.jsonl`). `--init remotion|html` prints that chain. The step named `render` is refused without a draft review and the approval before it.

## What the audit reports
- **Layers active in each span**, classified by family (`data/contract.json`: whole words of the cue `kind`, e.g. `wipe-in` is `wipe`): forbidden, allowed, or unclassified (a REVIEW row; `"strict_kinds": true` makes it a failure).
- **forbid rows**: a declared cue of the family inside the span is FAIL with its time; none is PASS **for the declared cues only**. A forbidden picture family also adds the measured rules `picture_untouched` (P1, P2) and `no_loose_graphics` (P3); a forbidden sound family adds `sfx_off_voice` (S5, S6). Those are what catch the layer nobody declared.
- **require rows**: the gates behind the rule, with their numbers as evidence. A gate that could not run (no voice stem, no clip) gives **NOT MEASURED**, never PASS; `--strict` makes WARN and NOT MEASURED fail too.
- **review rows** (`icons_whole`, `logo_whole`, `text_whole`, `contacts_present`, `nothing_cut`): REVIEW, with the question and the files to open. They cannot fail by themselves: the audit has no eyes. Answer them in the visual pass.
- **global rules** run review.py (R1-R7) and gain.py (G1, with `master_input`) on the film.
- **sound gates read `master_input`** (the film before mastering) when the contract names it, because a limiter tail or the master's level riding shifts the pauses. The evidence says so (`[S gates read master_input ...]`). Without `master_input` they read `film`.

Reports: `OUT/contrato.md` (table), `contrato.json`, `REVISAO.md`, `pack/`.

## What it cannot see
Text read from the picture (no OCR: contacts are checked by eye), a graphic or camera move no cue declares and the clip comparison cannot tell from the clip (a full-screen colour grade the clip also has), anything in a span of kind `graphic` beyond the cues, and the quality of the motion itself. A contract that passes is a floor, not a verdict.
