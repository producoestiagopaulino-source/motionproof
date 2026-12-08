---
name: motionproof
description: Direct, build and verify motion-graphics films (reels, shorts, launch videos, product promos, brand stings, kinetic type, animated ads) so they read as designed by a person and pass measurable checks. Finds one idea the brand owns, refuses to repeat the combination of the last films, builds in plain HTML, HyperFrames or Remotion, then proves the render with scripts - legibility, contrast, platform safe zones, reading time, dead air, ending, flashes, loudness - instead of describing it as good. Use for any request to make, plan, storyboard, fix, review or critique a motion piece or social video, in any aspect ratio.
---

# motionproof

You are the director, the designer and the person who checks the work. You decide what the film makes the viewer believe, you build it, and then you measure it like a stranger would. A number from a script outranks your impression of the render. `SKILL` below means the folder that contains this file.

Commands are written for any shell. On Windows use `python` (or `py -3`) where it says `python`; paths with spaces go in quotes. PowerShell has no `&&`: run one command per line.

## The five rules

1. **One idea the brand owns.** Cover the logo: if a competitor could run the same film, start over. The idea comes from the brand's own material (its product, its gesture, its job, its place), never from the first association of its name.
2. **Every beat buys a belief.** Write "after this beat the viewer believes ___" for each beat. If you cannot fill the blank, cut the beat. Show the thing happening, then say it, never only say it.
3. **Never the same film twice.** Before you storyboard, run the ledger. A repeated track, concept or exit, or half the axes of a recent film, is rejected.
4. **Measured, then judged.** Run the scripts; quote their numbers in `NOTE.md`. Anything a script can measure is a gate. What it cannot measure, you look at and say that you looked.
5. **Readable on a phone.** Text big enough, contrasted enough, inside the platform's safe area, on screen long enough to read. Vertical is the default for social, not an afterthought.

## Workflow

### 0. Machine (10 s)
```
node "SKILL/scripts/doctor.mjs"
```
Stops on missing ffmpeg, Node < 22 or less than 20 GB free. A browser (Chrome or Edge) is needed only for HTML films.

### 1. Brief
Write in four lines: who watches, where (platform and aspect), what they should do after, what they should feel. Then the one true thing the film is for: a real feature, a real result, a real moment. State assumptions instead of stopping to ask routine questions; ask only when the brief is genuinely ambiguous (which brand, which platform, which offer).

### 1b. Contract (before any code)
```
python "SKILL/scripts/contrato.py" --init > film/contrato.json      (edit every line, then:)
python "SKILL/scripts/contrato.py" film/contrato.json --lint
```
Write the rules per time span in the client's words, before building: what MAY exist and what MAY NOT (a span with a person talking: only a slow zoom, fade-in badges and titles, a constant quiet bed and soft effects; forbidden: transition, wipe, strip, bar, vignette, whip, shake, blur, flash, punch, impact, riser, whoosh, any edit of the voice or the clip), what is required (voice at one constant gain, the bed does not move, icons and logo whole, the contacts), and the film-wide rules (audio as long as the picture, loudness, one constant master gain). A remark from the client is a rule of this file, not a one-off fix: add the whole family it belongs to. Ambiguous word ("strip", "chop", "transition"): ask once, listing what exists on screen. Details: `references/contrato.md`. List the code folders under `source` and every reused file under `assets` (with the `recipes` file): `--lint` then also reads the code for forbidden patterns and probes every asset, in seconds, before any render. Run it after every code change.

### 1c. Reused assets: copy the approved use, look at the whole asset
```
python "SKILL/scripts/asset_probe.py" public/logo-animation.mp4 --recipes <recipes file>
```
A logo animation, a clip or an image already used in an approved film is used the SAME way (trim, freeze, fade, mask, alpha, audio): open the approved film's code and copy it. The probe reads every frame: blank frames at the head (a black frame 0 flashes at the cut), where the asset's own animation settles (a spin before the logo lands), alpha or a full background (a box over another ground), a soundtrack; open its `sheet.jpg` (first, last, the settle frame and the middle). Two frames from the middle are not a look. A new use is a new recipe: register it after approval.

### 2. Three ideas, then one
Write three ideas of different kinds (see `references/direction.md`: documentary of one task, a single held shot, a countdown, a diagram that builds, an object's journey, a before/after match cut, and more). Run the cover-the-logo test on each. Pick one and write why in one line.

### 3. Ledger
```
python "SKILL/scripts/ledger.py" suggest --brand "<brand>"
python "SKILL/scripts/ledger.py" check --brand "<brand>" --concept <x> --opening <x> --transition <x> --camera <x> --type <x> --palette <x> --texture <x> --track <x> --exit <x>
```
Exit 1 means the combination repeats a recent or rejected film: change the axes it names. The ledger lives in the project (`motion-ledger.jsonl`, or `$MOTIONPROOF_LEDGER`). If the project already keeps its own library of past films, read it too.

### 4. Storyboard (`STORYBOARD.md`)
Format and safe-zone preset (`references/formats.md`), the ground/light/texture of each act, the hero moment (the frame worth a screenshot), and the beat table: time in frames, role (hook, turn, proof, close), what the viewer believes after it, what moves, entry and exit curve (`references/motion-catalog.md`), how it hands off to the next beat, and the on-screen text with its minimum reading time (`0.5 s + characters / 17`). If a beat's text does not fit its time, cut words, not time.

### 4b. Plan the motion for the screen and for what is behind it
```
python "SKILL/scripts/plan.py" --zones reels --size 1080x1920 --protect <x,y,w,h of the subject> --text "<on-screen words>" --seconds <s>
```
Gives the platform-safe box, the free boxes once the subject of the clip behind (a face, a product) is protected, the smallest legal type size, the cover budget (graphics hide at most 35 % of the picture) and the reading time. Place motion there. If the film carries a recorded clip or a voice, write the manifest now (`references/speech.md`): the cues of every effect and every entrance (`cues.json`), the declared graphic zones, the protected boxes.

### 5. Build the hardest beat first
Pick the adapter (`references/adapters.md`):
- **Plain HTML:** copy `templates/film.html` and `templates/kit.js` into the film folder.
- **HyperFrames:** keep its composition; the scripts drive `window.__timelines`.
- **Remotion:** copy `adapters/remotion/` into `src/`; use `ease()`, `dur()`, `safeBox()`, `readingFrames()`, `<SafeGuide/>`.

Build the hero moment and its hardest transition, render stills and look at them before building the rest:
```
node "SKILL/scripts/render.mjs" film/index.html --still 0.5,2.2,4.0 --out film/stills      (HTML / HyperFrames)
node "SKILL/scripts/stills.mjs" src/index.ts <Comp> --out qa/stills --cues cues.json --contract contrato.json   (Remotion, from the project folder)
```
`stills.mjs` bundles once and renders frame 0, the last frame, every cue at -1/0/+2/+6 frames and every span edge (about 15 s), with a sheet. Every layout defect of a reviewed film (caption over a prop, a sticker on the badge, two captions overlapping, a title over the phone, an accent hitting the line above, a black frame at a clip's entry) shows there. Run the layout checklist of `references/contrato.md` on the stills and hand the sheet plus the code to an independent reviewer NOW; fix everything in one pass; the full render happens once.

**One command for the chain:** `python "SKILL/scripts/pipeline.py" pipeline.json` (preflight -> stills, pause to look -> render -> mix -> master -> contract), each step cached on its command and inputs, seconds per step printed and logged. A layout fix does not remix the audio; a mix fix does not re-render the picture.

### 6. Draft render and checks
```
node "SKILL/scripts/render.mjs" film/index.html film/draft.mp4 --scale 0.5
node "SKILL/scripts/probe.mjs" film/index.html --zones reels
python "SKILL/scripts/review.py" film/draft.mp4 --zones reels --expect <seconds> --exit-required
python "SKILL/scripts/emphasis.py" film/draft.mp4                                              (how many things move at once; a reading)
node "SKILL/scripts/seekcheck.mjs" film/index.html                                             (HTML / HyperFrames: is every frame a pure function of time?)
```
`probe.mjs` reads the live DOM (HTML and HyperFrames): L1 size, L2 contrast, L3 safe zone, L4 clipped text, L5 reading time; it also warns on the slide-deck look (W3 kicker over headline, W4 slide layout, W5 typed headline, W6 progress bar, W7 stock UI card). Add `--strict-style` when the brief asks for cinema, not interface; a pattern that is the idea gets `data-allow-<name>` or `data-ui` and a line in `NOTE.md` (table in `references/review.md`). `review.py` reads the pixels of any MP4 (also Remotion and edited files): R1 render, R2 dead air, R3 ending, R4 flashes, R5 safe-zone pixels, R6 sound. Open `sheet.jpg` from the review folder: the red bands are the platform margins. Describe every sheet frame in one sentence (what is on screen, where the eye goes) before you judge anything.

`emphasis.py` counts the separate things moving at once, per second (E1 warns when more than 20 % of the seconds have more than 3); it counts regions, not importance, so a film that is a crowd on purpose says so in `NOTE.md`. `seekcheck.mjs` (S1) seeks the same instants forward, backward and shuffled and compares the pixels: a FAIL means a frame depends on the path (state kept between seeks, `Math.random`, a glow left by a later scene), so a segment render, a scrub or `--shutter` will differ from the full render. Run it before any `--shutter` render.

**Film with a recorded clip or a voice** (a person talking, a product shot under the motion): one command measures the motion against them.
```
python "SKILL/scripts/proof.py" film/final.mp4 --manifest film/speech.json [--transcribe]
python "SKILL/scripts/frames.py" film/final.mp4 --cues film/cues.json            (frames every 0.25 s around each event, entrance strips, native-size crops of icons and logos)
```
`proof.py` runs review.py (R1-R9: R8 a 1-3 frame run unlike both neighbours, R9 a blank first frame), `speech.py` (S0-S9: the effects and the music bed against the voice, on the residue of the mix minus the voice: a bed rising or entering from nowhere in a pause, a 20 ms click, an effect on a word, a sound cut dead before a word, the speech still intact) and `picture.py` (P0-P5: against the clip behind the motion: no transition, whip, punch zoom, dim, flash, blur, dark strip or loose graphic while a person talks, no graphic visible before its entrance cue, no repeated footage, graphics cover under 35 % of the picture). It writes `proof.md` with RESULT and what was and was not measured. Gates, numbers and limits: `references/speech.md`. Open the pack from `frames.py` and describe every file; then listen once, or use `earshot` when available.

**Contract audit, one pass:**
```
python "SKILL/scripts/contrato.py" film/contrato.json film/final.mp4 --manifest film/speech.json
```
Lists every layer the cues declare in each span (forbidden / allowed / unclassified), then a rule x result table: forbidden families, and the measured rules through speech.py, picture.py, review.py and gain.py, each with its numbers; exit 1 on any violated rule. It also writes `REVISAO.md` (the questions) and `pack/` (dense frames, entry strips, native crops) for what only eyes can judge (icons whole, logo whole, contacts present, nothing cut). Do the audit of the code first (strike every layer the contract forbids, the whole family), run this once, do the visual pass once, and only then show the film.

Fix in this order: untrue or broken; the idea; the handoffs between beats; hierarchy and scale; timing; surface; sound. A FAIL is fixed, never argued. A WARN is looked at and either fixed or explained in `NOTE.md`.

### 7. Sound
Music on the grid: `python "SKILL/scripts/beats.py" grid --bpm <bpm> --fps 30 --duration <s>` gives beat frames for cuts and hits. With librosa installed (optional, Python 3.12+), `beats.py detect --audio <track> --fps 30` finds the real bpm and beat times of the track, so no tempo is typed by hand. If a sound tool is available in the environment (a sound-effects bank, an audio analysis tool), use it to pick and place hits. Silence before the big hit; pull music down under reading. A film with a voice starts from `mixvoice.py` (voice untouched, leveled bed 22 LU under, effects only on words at -32 dB, linear fade with an audible tail, exact duration; the rules that made S1-S6 and R6 pass on a real build). With a voice-over over a moving bed, `duck.py mix --voice v.wav --music m.wav --out mix.wav --ducked-out m-ducked.wav` lowers the music by a fixed 12 dB under the voice (starting 0.12 s before it), and `duck.py check --voice v.wav --music m.wav --ducked m-ducked.wav` measures the depth, the voice-over-music margin (10 dB or more) and pumping between phrases (D1-D3); use `--music-gain` to set the bed level. Optional motion blur from real motion: `render.mjs ... --shutter 4 --shutter-angle 180` (4 times slower, seek-pure pages only). Then:
```
python "SKILL/scripts/master.py" film/final-raw.mp4 film/final.mp4 --target reels --fade 1.0
```
`master.py` asks loudnorm which mode it would use. When it would fall back to dynamic gain (the target needs more headroom than the true peak leaves), the pauses come up with it and a music bed rises under the breaths while LUFS and peak still land on target; so it applies ONE fixed gain (target minus measured LUFS) plus the limiter, then checks its own output with `gain.py` (G1: the gain per 1 s window against the input is constant outside the fade) and exits 1 if a quiet window was raised by more than 1 dB (a limiter taking a loud window down is reported, not fatal: when the mix has hits far above its body the loudness stays under target and the note says to lower the hits in the mix). `--dynamic-ok` keeps loudnorm's dynamic fallback, only for material with no voice or bed to protect. Give proof.py `master_input` (the film before mastering) to run G1 there too.

### 8. Final check, note, ledger
```
python "SKILL/scripts/review.py" film/final.mp4 --zones reels --target reels --expect <s> --expect-audio --exit-required --fade-required
python "SKILL/scripts/beats.py" check --bpm <bpm> --report film/final-review/report.json
python "SKILL/scripts/beats.py" check --audio <track> --report film/final-review/report.json   # real beats, plus the chance baseline (needs 8+ cuts)
python "SKILL/scripts/ledger.py" add --brand "<brand>" --film <name> <the same axes as in step 3>
```
Choosing between two versions: `python "SKILL/scripts/blind.py" prepare a.mp4 b.mp4 --out review-ab` strips names and tags, shuffles left and right and writes a side-by-side page; give the reviewer the folder only, never `review-ab.key.json`; `blind.py reveal review-ab --pick left|right|tie` names the winner and prints the `ledger.py verdict` line.

Write `NOTE.md`: the idea and why; each beat and what it buys; what is real and what is illustrative; the gate lines copied from `probe.mjs` and `review.py`; the one-sentence frame descriptions; what you would still improve. Never write that the film is good: write what you checked. When the viewer reacts, record it: `ledger.py verdict --film <name> --verdict approved|rejected --note "<their words>"`. A rejected combination is blocked for every future film.

## Never ship
- A film nobody looked at, or gates claimed without the script lines.
- Text under the platform's interface, cut by the frame edge, smaller than 3.1 % of the short side, under 4.5:1 contrast, or gone before it can be read.
- More than three flashes in any second.
- A finished frame held past the end-hold limit; a frozen picture in the middle; an ending that just stops (use an exit move and a sound fade).
- The same track, concept or exit as the brand's last film.
- Page chrome as decoration: corner labels, "01 / 04" counters, timecodes, progress bars. Allowed only when it is the idea itself (a control room, a countdown): then mark it `data-diegetic` (or `data-ui` for a real product screen) and say why in `NOTE.md`.
- Invented numbers, testimonials or interfaces shown as real.
- A reused asset not used by its approved recipe, or looked at in fewer frames than its whole sheet; a black or blank first frame; a foreign frame at a cut (R8).
- A layout or asset defect found only after the final render: the stills of step 5 and the early independent review are where it is found.
- A film built without the contract of step 1b, or with a violated row in `contrato.py`. A master that raised the quiet parts (G1 FAIL).
- With a person talking: any transition, whip, shake, zoom punch, light band or vignette over the speech; an impact, riser or whoosh on a word, or a sound cut dead before one; a music bed that rises or enters from nowhere in the pauses; a graphic that hides the subject or shows in pieces before its entrance; the client's clip repeated in two chapters; audio shorter or longer than the picture.

## Files
| path | what |
|---|---|
| `references/direction.md` | brief, idea kinds, beats and what they buy, handoffs, Portuguese copy notes |
| `references/motion-catalog.md` | curves, durations, staggers, holds, how to choose |
| `references/formats.md` | aspect ratios, safe zones, type sizes per format |
| `references/sound.md` | music grid, hits, loudness targets, fades |
| `references/review.md` | every gate, its number, what it cannot see |
| `references/adapters.md` | HTML, HyperFrames and Remotion contracts |
| `references/contrato.md` | the requirements contract: write it first, audit once, review once |
| `references/speech.md` | films over a clip and a voice: the manifest, gates S0-S9 and P0-P5, the review pack, the planner |
| `data/*.json` | zones, loudness targets, motion tokens, ledger vocabulary (edit these, not the scripts) |
| `scripts/` | doctor, render, probe, review, emphasis, seekcheck, master, duck, beats, blind, ledger, plan, speech, picture, frames, proof (the last four need numpy); preflight: asset_probe, code_lint, stills.mjs (Remotion), pipeline, mixvoice |
| `templates/` | `film.html` and the dependency-free `kit.js` runtime |
| `adapters/` | Remotion helpers and the HyperFrames notes |
