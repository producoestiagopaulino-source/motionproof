# Review: every gate, its number, its blind spot

A gate is a floor. Passing all of them means nothing is broken in the ways a script can see; it does not mean the film is good. Write what you checked, never that the film is good.

## probe.mjs (HTML and HyperFrames, live DOM)
| rule | fails when | blind spot |
|---|---|---|
| L1 size | rendered font size < 3.1 % of the short side, for 0.3 s or more | text inside canvas, images, video |
| L2 contrast | median WCAG ratio of text colour over the pixels under it < 4.5 (< 3 for large text) | gradient-filled text (transparent colour) is skipped |
| L3 safe zone | a text box inside the platform margins for 0.3 s or more | non-text focal objects |
| L4 clipped | less than 98 % of a text box visible (frame edge or overflow), for 0.3 s or more | |
| L5 reading time | a text block fully visible for less than 0.5 s + characters / 17 | assumes one reader pace |
| W1 overlap | two visible text blocks overlap (ghost text from a previous scene) | warning only |
| W2 chrome | small corner text, tracked capitals, counters or timecodes | warning only; `data-diegetic` silences it |

### Style warnings (W3-W7): the film looks like a slide deck or a stock app screen
WARN by default, FAIL with `--strict-style`, switched off one by one with `--skip W4,W6`. Text inside `data-diegetic` or `data-ui` (a declared interface surface: the product screen is the subject) never counts. Each rule has its own opt-out on the element or an ancestor.
| rule | warns when | opt-out | blind spot |
|---|---|---|---|
| W3 kicker | a line at most 40 % of the headline's size sits right above it (gap up to one headline size), sharing its left edge or its centre, for 0.3 s or more; a headline is text of 5 % of the short side or larger | `data-allow-kicker` | an eyebrow drawn as an image |
| W4 slide | a left-aligned headline starting in the left 20 % of the frame comes with media or a card on its right, a smaller subtitle under it, a kicker, or wraps to 2+ lines, for 1.2 s or more in a row | `data-allow-slide` | centred or right-aligned decks |
| W5 typed | the same element's text grows 5+ times by at most 4 characters, each state a prefix of the next, 8+ characters in all (a trailing caret is ignored) | `data-allow-typing` | letters revealed by opacity, clip-path or a mask |
| W6 progress | an element with no text, under 1.2 % of the short side thick, grows along its length 5+ times over 1 s or more, never shrinking, by 15 % of the frame or more | `data-allow-progress` | bars drawn in SVG strokes or canvas |
| W7 stock card | a rounded card with a fill holds 2+ of: a greeting ("bom dia", "good morning", "olá,"), a "label · value" line, a coloured status dot, zinc-grey text, for 0.3 s or more | `data-allow-card` | cards built from images |

Opt-outs: `data-texture`, `data-diegetic`, `data-ui`, `data-allow-unsafe`, `data-allow-crop`, `data-allow-kicker`, `data-allow-slide`, `data-allow-typing`, `data-allow-progress`, `data-allow-card`. Each one used must be explained in `NOTE.md`.

## review.py (any MP4)
| gate | fails when |
|---|---|
| R1 render | under 75 % of frames carry picture, under 20 % of frames change, duration off `--expect` by more than one frame (min 0.05 s), no audio with `--expect-audio` |
| R2 dead air | a flat-field run longer than 3 frames inside the film (a black open up to 1 s is allowed), a frozen picture longer than `--freeze-max` (2.0 s) before the end; the contract's `end_card` (`--contrato`) may stand still |
| R3 ending | end hold longer than `--end-hold-max` (1.4 s); with `--exit-required`, end hold over 0.6 s or under 0.25 s of motion in the last second |
| R4 flashes | more than 6 opposing luminance transitions (more than 3 flashes) in any 1 s, in any of 9 screen cells; transitions are swings of 0.1 relative luminance with the darker side under 0.8 |
| R5 safe zones | persistent edges (in two consecutive samples 0.5 s apart) cover 1.2 % or more of a margin band; WARN by default, FAIL with `--strict-zones` |
| R7 a/v parity | the audio and video streams differ by more than `--av-parity` (0.15 s) or start apart (a truncated mix passes R1-R6 because the silent tail is measured inside the audio only) |
| R8 blips | a run of 1-3 frames sits outside both neighbours (mean luma 40 levels beyond their range) or is a short flat run between two pictures: the black frame 0 of an embedded clip at a cut, a white pop. R4 counts strobing and R2 flat runs over 3 frames, so a single foreign frame passed both on a reviewed film (`--blip-max` allows designed ones) |
| R9 first frame | frame 0 is one flat colour: WARN, FAIL with `--first-frame-required` (set by a contract with `first_frame_full`) |
| R6 sound | integrated loudness off target by more than 1.5 LU, true peak above target, silent tail over 0.3 s, and with `--fade-required` no 6 dB drop in the last 0.25 s |
A frame "changes" when at least 0.1 % of the analysis pixels move by 4 levels or more, so small text moving on a large ground still counts.

`RESULT PASS` means no gate said FAIL. R5 and R9 only warn without `--strict-zones` and `--first-frame-required`, and a film without sound passes without `--expect-audio`. It says nothing about the contract (`contrato.py`), the voice (`speech.py`), the clip (`picture.py`), a wrong site or phone, text over text, text behind an object, an empty lower third or reading time in Remotion.

Blind spots: R4 is an approximation of the WCAG general-flash rule, not a certified photosensitivity test, and it ignores the red-flash rule. R5 cannot tell text from a sharp static texture: that is why it warns, and why the sheet shows the margins in red. Motion mean is printed as a reading, never as a gate.

## emphasis.py (any MP4): E1 emphasis budget
Samples 10 times a second; a block of the picture moves when 10 % of its pixels change by 16 levels or more; neighbouring blocks are one focus (at least 2 blocks); a move over more than half the frame (camera, whole-frame transition) is ONE focus. Per second it keeps the busiest sample. WARN when more than 20 % of the seconds have more than 3 foci; `--strict` makes it FAIL; `--limit` and `--max-share` change the numbers.

Calibrated on 14 real films (07/12/2026): the approved cinetic reel (mean 0.87 foci at once, busiest second 3, 0 % over), the Project X reel (mean 0.16), Brilho segment reels (0-31 % over), a talking-head short (0 %). Three films warn: a vignette (33 %), a thank-you film (38 %) and the Brilho "Empresas" reel (31 %), whose idea is a wall of 540 tiles flipping in seven waves, so busy on purpose and approved. That is why E1 is a reading you quote in `NOTE.md`, not a pass/fail gate in `review.py`: the script cannot know that a crowd is the idea.
Blind spots: it counts regions, not importance (a hero and a cursor are one focus each); two things that touch merge; a drift under 16 levels per 0.1 s is invisible.

## seekcheck.mjs (HTML, HyperFrames, GSAP, CSS): S1 seek purity
Seeks 8 instants (0, the last frame and 6 spread between) forward, backward and shuffled, screenshots each, and compares the three pictures by PSNR: FAIL under 80 dB (`--psnr`). 80 dB tolerates a few pixels off by one level (a cold first frame against a later one measured 116 dB); a block moved 3 px measured about 21 dB.
Validated on real films: three HyperFrames pages and the template pass; the Helen Cristina film fails at 23-29 dB, and the pictures differ by a white glow in the top-left corner that is only there on the first, forward visit. A FAIL does not break a forward full render (render.mjs only seeks forward), it breaks segment renders (`--from`), scrubbing and anything that revisits a time. `--shutter` only moves forward inside a frame, but run S1 first anyway.
Blind spots: same browser and machine only; effects driven by the wall clock that are quiet at the sampled instants; Remotion films (pure by construction, render the same frame twice to prove it).

## duck.py (stems): D1-D3
`duck.py mix` lowers the music by exactly `--depth` dB (default 12) where the voice speaks (energy at least 40 dB under the voice's peak and 8 dB over its room noise, gaps under 0.35 s bridged), starting `--attack` (0.12 s) before the voice and returning over `--release` (0.5 s). It is a gain curve from the voice stem, not a compressor, so the depth does not depend on how loud the voice is. `duck.py check` works on any ducked music track:
| gate | fails when |
|---|---|
| D1 depth | the music drops by more or less than `--depth` +-2 dB under the voice (the bed level `--music-gain` is not counted as ducking) |
| D2 margin | the voice is under `--min-margin` (10) dB above the music while it speaks |
| D3 pumping | the music differs by more than 0.7 dB from the original between the voice windows, ramps excluded (skipped when the voice never pauses) |
Validated on real speech (a 20 s cut of a talking short) over the mx_124 track: no ducking measures 0 dB depth and a -5.8 dB margin; 12 dB of ducking at the track's full level still leaves only 6.4 dB of margin and FAILS D2, so the bed needs `--music-gain -8` (14.4 dB margin).
Blind spots: the voice is found by energy; the margin is a level, not intelligibility, so listen once.

## blind.py (two versions)
A tool, not a gate. `prepare` copies both films without names, tags or encoder strings, in random order, to `left.mp4` and `right.mp4` plus a side-by-side page; the key is written outside the folder as `<folder>.key.json`. It warns when length differs by over 0.5 s or loudness by over 1 LU (the louder one wins blind tests). `reveal --pick` names the winner and prints the `ledger.py verdict` command. Reviewing is not repeatable with the same reviewer who made the film: use a person or an agent that did not write it.

## render.mjs --shutter (motion blur)
`--shutter N` renders N sub-frames inside every frame (centred on the frame time) and averages them with ffmpeg `tmix`; `--shutter-angle` is the open share of the frame in degrees (180 default, 360 continuous). Cost is N times the render time (4 sub-frames: 7.7 fps against 22 fps on the test page). It needs a seek-pure page, because it asks for times between frames. Measured on a square moving 20 px per frame: 0 mid-grey edge pixels sharp, 2400 with `--shutter 4 --shutter-angle 360`. Optional polish for fast type and whips, not a gate: nothing measures whether blur looks good.

## Speech films: speech.py, picture.py, frames.py, plan.py, proof.py
A film that carries a recorded clip and a voice is measured against them: see `references/speech.md` (gates S0-S9 for the sound of the motion against the voice, P0-P5 for the motion against the clip, the manifest, the review pack and the planner).
`review.py` takes `--flat-gap-max S` (a flat colour beat this short between two shots is a WARN in R2; profile `fala-vertical.json` sets 0.2).

## Profiles
Save a house standard once and pass it every time:
```json
{ "zones": "reels", "target": "reels", "exit_required": true, "fade_required": true, "expect_audio": true }
```
`python scripts/review.py film.mp4 --profile house.json`

## The look routine (after the numbers)
1. Open `sheet.jpg`. Describe every frame in one sentence: what is on screen, where the eye goes.
2. Thumbnail test: which frame would someone screenshot? If none, the hero moment is missing.
3. Cover test: hide the text; does the picture still tell the beat?
4. Watch once at full speed with sound, once silent.
5. Fix in order: untrue or broken; the idea; handoffs; hierarchy and scale; timing; surface; sound.
