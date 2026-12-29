# Sound

## Picture and music share one clock
- Choose the track first when the film is cut to music. `beats.py detect --audio <track>` reads the real bpm and beat times (librosa, optional); the first detected beat is not always a downbeat, so listen once before using it as `--offset`. Or get the tempo and the time of the first downbeat by ear, then `python scripts/beats.py grid --bpm <bpm> --offset <s> --fps 30 --duration <s>` gives every beat as a frame.
- Put cuts and big arrivals on beats, not all of them: a cut exactly on every beat becomes a metronome. After the final render, `beats.py check --report <review>/report.json` shows which cuts landed within one frame of a beat.
- The ledger's `track` axis stops the same track coming back within three films of a brand.

## Hits
- One to three hand-placed hero hits per film, on the moments that change belief (the reveal, the proof landing, the mark arriving).
- Silence or a drop just before the biggest hit makes it land.
- A whoosh under every move is noise. A sound for the cursor click, the stamp, the switch is detail.
- If the environment has a sound-effects bank or an audio analysis tool, use it to choose hits and to check the mix; this skill only measures the result.

## Voice
Write lines at about 2.5-3 words per second, one short line per beat. On-screen words land 0-2 frames before they are heard.
When Tiago speaks, the music is low and constant and no effect falls on a word: use `mixvoice.py`, not ducking. Under any other voice-over the music may step back by a known amount, not by a compressor's guess: `python scripts/duck.py mix --voice v.wav --music m.wav --out mix.wav --ducked-out m-ducked.wav --depth 12 --music-gain -8`, then `duck.py check` (D1 depth, D2 margin of 10 dB or more, D3 pumping). A full-level track needs a lower bed too: 12 dB of ducking alone left 6.4 dB of margin on a real track. Then `master.py` for loudness.

## Delivery targets (`data/targets.json`)
| target | integrated | true peak |
|---|---|---|
| reels, tiktok, shorts, youtube | -14 LUFS | -2 dBTP |
| web, podcast | -16 LUFS | -2 dBTP |
| broadcast | -23 LUFS | -1 dBTP |
Tolerance in review.py: +-1.5 LU. `master.py` gets there with a two-pass linear loudnorm (or, when loudnorm would silently switch to dynamic gain and ride the level, one fixed gain plus the limiter) and leaves the video stream untouched; G1 (`gain.py`) checks that the master changed the level by one constant gain, outside the fade. If a project has its own house target, add it to the JSON and use `--target`.

## Ending
The film ends with a fade on the music, together with the picture's exit move: 0.8-1.5 s for music at full level, about 0.4 s for a bed 22 LU under a voice (`mixvoice.py` computes it). In a film with speech the exit move belongs to the end card, after the last word; over the speech only fades. `review.py --fade-required` checks that the last 0.25 s is at least 6 dB below the two seconds before it, and R6 fails a silent tail longer than 0.3 s (the music ended before the picture).
