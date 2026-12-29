# Motion over a clip, and over a voice: what is measured

A motion film that carries a recorded clip (a person talking, a product shot) has two more things to prove than a pure
animation: that the motion does not hide or damage the clip, and that its sound does not step on the voice or the music
bed. These scripts measure both. Everything is about the motion layer: the clip and the voice are the reference.
Needs numpy (`pip install numpy`); Whisper (`pip install faster-whisper`) is optional.

## The manifest (`speech.json`)
Paths are relative to the file. Every key is optional; what is missing is reported as "not measured".
```json
{
  "voice": "voice-stem.wav",       "voice_start": 6.0,
  "words": "words.json",           "speech": [6.0, 63.4],
  "cues": "cues.json",             "language": "pt",
  "source": "clip.mp4",            "source_start": 0,
  "overlay_zones": [[0, 0, 1, 0.25], [0, 0.62, 1, 0.38]],
  "protect": [[0.25, 0.2, 0.5, 0.4]],
  "allow_repeat": []
}
```
- `voice`: the raw voice, no music. `voice_start` is the film second where its first sample plays (or `"auto"`).
- `words`: `[{"w","s","e"}]` (relative to `voice_start`) or `{"voiceStart","words"}`. Pauses are the gaps between words.
- `cues`: `{"sfx":[{"t","kind","dur","gainDb"}], "visual":[{"t","dur","kind","bbox":[x,y,w,h],"bleed"}]}`, `t` in film seconds,
  `bbox` as 0-1 fractions. `visual` is where a graphic enters; `kind` of an effect says what it is (impact, riser, whoosh, tick...).
- `source`: the clip under the speech; `source_start` is the clip second shown at `speech[0]`.
- `overlay_zones`: where graphics are always allowed (captions, badges). Anything else that differs from the clip is a finding.
- `protect`: boxes of the subject (a face, a product) the graphics must not cover.

## speech.py: the sound of the motion against the voice (S0-S9)
The voice stem is filtered by its own transfer function mix <- stem (EQ, compressor curve, level riding of the mix) and
subtracted, so the residue is music and effects only. Then, over the pauses and the words:

| gate | fails when |
|---|---|
| S0 alignment | the stem does not line up with the film (coherence under 0.25; WARN under 0.5) |
| S1 bed in pauses | more than 3 windows of 100 ms above the bed + 3 dB (music or an effect rising in a pause) |
| S2 bed level | the bed varies more than 3 dB between pauses, or sits less than 20 dB under the voice (RMS of the voiced windows); WARN, never PASS, when the bed varies over the limit but the pauses add up to under 2 s (too few windows to judge it) |
| S3 steps | a jump over 6 dB between 100 ms windows inside a pause (music entering from nowhere) |
| S4 clicks | a 20 ms window in a pause over the bed + 4 dB (a 60 ms kick a 50 ms follower flattens) |
| S5 cues | any declared effect, strong or soft, at any level, overlaps a word by more than 0.05 s (the error of the word times); WARN when a strong one ends within 80 ms of a word. Give each cue its `dur`: without it 0.5 s is assumed (more for impacts, risers, whooshes) |
| S6 under the voice | residue under the words stays over the bed + 9 dB for 0.2 s (an effect covering the voice) |
| S7 dry cut | a 15 dB fall in 40 ms from an effect level within 0.25 s before a word (a sound that stops from nowhere) |
| S8 speech | with `--transcribe` (or `--hyp words.json`): more than 12 % divergence from the words, or more than 6 lost |
| S9 sync | WARN: a strong effect is not audible where its cue says, or has no `visual` event within 0.1 s |

Residue is `min(residue, mix)`: when the mix is quieter than the stem (a mouth click the mix removed) nothing was added, so it does not count.
Without a voice stem the residue is the raw mix and S1-S4, S6, S7 are approximate. The gate measures the music and effects
against the voice, so run it on the mix before mastering when mastering rides the level hard; on the master the limits can read tighter.
`contrato.py` does this by itself: with `master_input` in the contract the S gates read that film, and every other gate reads `film`.

### Mixing a voice film so S1-S6 pass (learned on a real build)
- Level the bed before it meets the voice: band-pass about 220-1800 Hz, a fast leveler (0.18 s, +-12 dB), a soft limiter, a second short leveler. A raw music track has kick and hat transients that read as clicks (S4) and steps (S3) in every pause.
- Sound effects: never on a word. Place them before or after the speech, or in a pause at about -32 dB against the voice peak, 0.2 s long; a louder one there is a click or a step (S4, S3) and a tail that reaches the next word fails S5.
- Never let the bed swell inside a pause (S1). Swell only in the opening and in the closing graphic, outside the speech span.
- Keep an audible tail in the closing fade (R6: envelope over -50 dB, silent tail at most 0.3 s). The lower the bed, the shorter the fade: `mixvoice.py` measures the bed and computes it (about 0.4 s at 22 LU, 0.3 s at 24) and warns when the bed is too low for any fade (26 LU and more).
- Master with a fixed gain and a limiter (`master.py --no-fade`), then check G1 (uniform gain). The speech gates are read before mastering.
- `scripts/mixvoice.py` applies all of the above in one pass (voice untouched, leveled bed 22 LU under, effects 0.2 s at -32 dB to the voice peak at the times you give, linear fade with an audible tail, exact duration, optional mux of the film before mastering). Start from it; change a number only with the gate that asks for it.

## picture.py: the motion against the clip behind it (P0-P5)
Every film frame in the speech span is matched to the clip (scale and shift searched per frame, regularised so flat or
blurred frames do not wander); what does not match is measured.

| gate | fails when |
|---|---|
| P0 source | the clip is not what the film shows (median match under 0.5): fix `source_start` or `speech` first |
| P1 edge strips | an edge (left, right, top, bottom) is dark (under 14, or under a fifth of the clip's own edge, so a thin black strip on a bright clip counts) or differs from the clip's own edge by 35 levels while its inside matches, in more than 2 frames |
| P2 camera and effects | framing outside 0.96-1.20 of the opening framing, zoom over 4 %/s (taken on the framing smoothed over 1 s, because the tracker moves in steps of 0.02: a slow zoom must not read as a jump, a punch zoom still does), shift over 2 % of the width, match to the clip drops (whip, punch zoom), brightness off the clip by 12 levels for 2 frames (a dim, a flash, a vignette), or softer than the clip (a blur) |
| P3 graphics | a block differs from the clip by 40 levels outside `overlay_zones`; a declared graphic shows more than 0.25 s before its entrance cue (a logo piece waiting on screen); WARN when a graphic touches the frame edge (cut?) |
| P4 repeats | the same footage plays twice (1.5 s or more, 4 fps fingerprints) or the clip shows outside the speech |
| P5 cover | graphics hide more than 35 % of the picture for 0.5 s, or more than 10 % of a `protect` box for 0.5 s |

The first and last 0.8 s of the speech are left out of P1-P3 and P5: the entry into and exit from the speech may move
(`transition_s` in `data/speech.json`). In a film with a person talking there is no transition inside the speech.
Without `source`, P0-P3 are "not measured" and P1 only looks for a flat dark strip.

## What no script sees (so look, with the pack)
`frames.py film.mp4 --cues cues.json` writes sheets of frames every 0.25 s around each event, a strip of each entrance box
(-0.25 to +0.5 s) and native-size crops of icons and logos. An icon drawn as an open arc reads as cut; a logo that pops
whole is fine, one that waits in pieces is not. Describe every file in a sentence.
For sound: `earshot` (timeline, describe, measure) when available, or listen once with the film open.

## Planning before building: `plan.py`
`python scripts/plan.py --zones reels --size 1080x1920 --protect 0.25,0.2,0.5,0.4 --text "words on screen" --seconds 2`
gives the platform-safe box, the boxes left free once the subject is protected, the smallest legal type size, the cover
budget and the reading time of a text. Place graphics there; `picture.py` P5 enforces it afterwards.

## One command: `proof.py`
`python scripts/proof.py film.mp4 --manifest speech.json` runs review.py (R1-R7), speech.py and picture.py and writes
`proof.json` and `proof.md` with RESULT, the number behind each gate, what was measured and what was not. The default
profile with a manifest is `profiles/fala-vertical.json` (exit and fade required, a flat colour beat of 0.2 s between shots is a WARN).

## Calibration
Thresholds are in `data/speech.json` (edit these, not the scripts). They were set on a real talking-head film with a voice
stem: the accepted mix passes, and injected defects (a 60 ms kick in a pause, music swelling in a pause, an impact on a word,
a sound stopping dead before a word; a dark strip, a light band, a dim, a blur, a punch zoom, a loose box, repeated footage)
fail. Recalibrate when a viewer disagrees: change the number, keep the case as a test.
