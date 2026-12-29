# motionproof

An agent skill for motion graphics that proves its work. It directs a film around one idea the brand owns, refuses to repeat the last films, builds in plain HTML, HyperFrames or Remotion, and then measures the render: legibility, contrast, platform safe zones, reading time, dead air, the ending, flashes and loudness. Numbers from scripts, not adjectives.

It works with any agent that reads a `SKILL.md` folder. Everything runs locally and offline.

- **Requirements:** Node.js 22+, Python 3 (standard library only), FFmpeg with ffprobe. A Chromium browser (Chrome or Edge) only for HTML films.
- **No npm install, no pip install, no API keys.**
- **Windows, macOS, Linux.** Paths, browser discovery and console output are tested on Windows.

## What it checks

| script | input | checks |
|---|---|---|
| `probe.mjs` | HTML / HyperFrames page | L1 text size, L2 WCAG contrast against the real pixels under the text, L3 platform safe zone, L4 text clipped by the frame, L5 reading time; warns on overlapping text, page chrome and the slide-deck look (kicker over headline, left-anchored slide layout, typed headline, progress bar, stock UI card), FAIL with `--strict-style` |
| `review.py` | any MP4 (also Remotion, editors) | R1 render, R2 dead air and mid-film freezes, R3 ending (end hold, exit move), R4 flashes (WCAG-style), R5 detail inside the safe-zone margins, R6 loudness, true peak, silent tail, fade-out; a still end card declared in the contract is excused from R2 (`--contrato`); writes a contact sheet with the margins drawn |
| `ledger.py` | the film's ingredients | takes labels from `data/vocabulary.json`, rejects a combination that repeats the brand's recent films or any rejected one, says which old lines it could not compare and which films have no verdict; suggests unused options |
| `emphasis.py` | any MP4 | E1 emphasis budget: separate things moving at once, per second (a reading; warns over 3 at once for more than 20 % of the seconds) |
| `seekcheck.mjs` | HTML / HyperFrames page | S1 seek purity: the same instants seeked forward, backward and shuffled must give the same picture (PSNR 80 dB or more) |
| `master.py` | MP4 or audio | two-pass loudness normalisation to a delivery target, fade-out, video copied; switches to one fixed gain plus limiter when loudnorm would fall back to dynamic gain, and checks its own output with `gain.py` |
| `gain.py` | a film before and after mastering (needs numpy) | G1: the master applied one constant gain (per 1 s window, outside the fade); a quiet part raised by a dynamic normaliser fails |
| `contrato.py` | a contract (JSON, per time span: forbid, allow, require) and the film | audits the layers active in each span and a rule x result table through the speech, picture, review and gain gates, exit 1 on a violation, and writes the review pack (`references/contrato.md`) |
| `duck.py` | voice and music stems | music lowered by a fixed depth under the voice, then D1 depth, D2 voice-over-music margin, D3 pumping measured |
| `blind.py` | two MP4 versions | blind A/B: names and tags stripped, random left and right, a side-by-side page, the key kept outside the folder |
| `beats.py` | BPM, or a track (`--audio`, needs librosa) | beat grid in frames, real bpm and beats of a track, and how many cuts land on a beat against what chance would give |
| `plan.py` | screen preset, protected boxes, text | the platform-safe box, the free boxes around the subject of the clip behind, the smallest legal type, the cover budget, the reading time |
| `speech.py` | a film or mix, the voice stem, words, cues (needs numpy) | S0-S9: the music bed and effects against the voice, measured on the mix minus the voice: bed rising or stepping in a pause, 20 ms clicks, effects on a word, sounds cut dead before a word, speech still intact (Whisper, optional), sound and picture in sync |
| `picture.py` | a film and the clip behind its motion (needs numpy) | P0-P5: no transition, whip, punch zoom, dim, flash, blur, dark strip or loose graphic over the speech; no graphic visible before its entrance cue; repeated footage; how much of the clip the graphics hide |
| `frames.py` | a film and its cues | the review pack: dense frames around each event, entrance strips, native-size crops of icons and logos |
| `proof.py` | a film and a manifest | one command: review R1-R9, speech, picture; one `proof.md` with RESULT and what was and was not measured (`references/speech.md`) |
| `asset_probe.py` | a reused asset (logo animation, clip, image) | every frame read: blank head/tail, where its own animation settles, alpha, sound, corner colour, a sheet; prints the approved recipe from a recipes file |
| `code_lint.py` | the film's source (Remotion, HTML, CSS) | patterns a contract forbids (wipe, transition, page flip, sparkle, shake) and layout risks (tight line-height with accented capitals, overflow cutting a big glyph, a video from its frame 0, `Math.random`) before any render |
| `stills.mjs` | a Remotion composition | one bundle, one browser: frame 0, last frame, every cue -1/0/+2/+6 frames, span edges, sheet (about 15 s) |
| `pipeline.py` | a `pipeline.json` of steps | the chain in one command, each step cached on its command and inputs, a pause to show the preview, no final render without a reviewed half-size draft and the approval (`--init remotion\|html` prints the chain), seconds per step |
| `mixvoice.py` | voice, bed, effects | the reference mix of a voice film (leveled bed 22 LU under, effects at -32 dB, linear fade as long as R6 allows, exact length) |
| `render.mjs` | HTML / HyperFrames page | deterministic frame-by-frame MP4 or stills; `--shutter N` averages N sub-frames per frame for motion blur |
| `doctor.mjs` | the machine | Node, Python, FFmpeg, browser, free disk |

Every gate has a number, an exit code and a documented blind spot (`references/review.md`).

## Install

Clone into the folder your agent loads skills from, for example:

```
git clone <this repository> ~/.agents/skills/motionproof
node ~/.agents/skills/motionproof/scripts/doctor.mjs
```

Windows (PowerShell):

```
git clone <this repository> "$HOME\.agents\skills\motionproof"
node "$HOME\.agents\skills\motionproof\scripts\doctor.mjs"
```

Use whatever skills folder your agent reads; the skill only needs to find `SKILL.md`. If the browser is not found, set `CHROME_PATH` to the Chrome or Edge executable.

## Quick start

```
node scripts/render.mjs templates/film.html out/demo.mp4
node scripts/probe.mjs templates/film.html
python scripts/review.py out/demo.mp4 --expect 6 --exit-required
```

Remotion: copy `adapters/remotion/` into your `src/`, use `ease('land')`, `safeBox('reels', w, h)` and `readingFrames(text, fps)`, render as usual, then run `review.py` on the MP4.

## Tests

```
python tests/run_all.py
```
Builds video fixtures with FFmpeg's generators (no fonts, no network) in a temporary folder, runs every script, checks exit codes and key lines, and deletes the folder. Browser tests are skipped when no browser is present. Current result: 73 passed (32 without a browser).

## Layout

```
SKILL.md              the workflow the agent follows
references/           direction, motion catalog, formats, sound, review, adapters
data/                 zones, loudness targets, motion tokens, ledger vocabulary (edit these, not the code)
scripts/              doctor, render, probe, review, emphasis, seekcheck, master, duck, beats, blind, ledger (+ cdp.mjs, a tiny DevTools client)
templates/            film.html and kit.js, a dependency-free seek-safe runtime
adapters/             Remotion helpers and HyperFrames notes
tests/                run_all.py and HTML fixtures
```

## Limits

- Pixel checks cannot tell text from sharp texture, so the safe-zone pixel check warns instead of failing unless `--strict-zones`.
- The flash check approximates the WCAG general-flash rule; it is not a certified photosensitivity test and ignores the red-flash rule.
- `probe.mjs` cannot read Remotion's DOM; Remotion films get design-time helpers and the pixel checks.
- Safe-zone values change when platforms change their interface; they live in `data/zones.json`.
- `emphasis.py` counts regions, not importance, and cannot know that a crowd is the idea: it is a reading, not part of `review.py`'s RESULT.
- `seekcheck.mjs` proves repeatability on this browser and machine only.
- `duck.py` finds the voice by energy; a loud breath or room noise counts as voice, and the margin is a level, not intelligibility.
- Passing every gate means nothing measurable is broken. It does not mean the film is good.

## License

MIT. See `LICENSE` and `NOTICE`.

---

## Em português

**motionproof** é uma skill de agente para motion graphics que prova o próprio trabalho. Ela dirige o filme em torno de uma ideia que pertence à marca, recusa repetir a combinação dos últimos filmes, constrói em HTML puro, HyperFrames ou Remotion e depois mede o render: tamanho e contraste do texto, zona segura de cada plataforma, tempo de leitura, quadro morto, final com saída, flashes e loudness. Número de script, não adjetivo.

**Requisitos:** Node.js 22+, Python 3 (só biblioteca padrão), FFmpeg com ffprobe. Navegador Chrome ou Edge só para filmes em HTML. Sem `npm install`, sem `pip install`, sem chave de API. Funciona no Windows (PowerShell), macOS e Linux.

**Instalação:** clone o repositório na pasta de skills do seu agente e rode `node scripts/doctor.mjs`. Se o navegador não for achado, defina `CHROME_PATH`.

**Fluxo:** briefing em quatro linhas, três ideias de tipos diferentes e uma escolhida, `ledger.py check` contra os últimos filmes da marca, storyboard com o que cada beat faz o espectador acreditar, o beat mais difícil primeiro, rascunho, `probe.mjs` e `review.py`, correção, som com `master.py`, revisão final e `NOTE.md` com os números. O veredito de quem assistiu entra no ledger, e uma combinação reprovada fica bloqueada para sempre.

**Cara de slide:** o `probe.mjs` avisa quando o filme parece apresentação ou tela de aplicativo genérica: linha pequena em cima do título (W3), título encostado à esquerda com mídia, subtítulo ou duas linhas (W4), título digitado letra a letra (W5), barra de progresso (W6) e cartão de interface com saudação, bolinha de status, "rótulo · valor" ou texto cinza (W7). É aviso; `--strict-style` reprova e `--skip W4,W6` desliga regra por regra. Quando o padrão é a ideia, marque o elemento com `data-allow-<nome>` ou `data-ui` e explique no `NOTE.md`.

**Português na tela:** o texto em português ocupa mais espaço que o inglês; planeje o layout no texto final, corte palavras antes de diminuir a letra e use `toLocaleString('pt-BR')` para números.

**Novidades de 07/12/2026:** `emphasis.py` (quantas coisas se movem ao mesmo tempo), `seekcheck.mjs` (cada quadro depende só do tempo), `duck.py` (música abaixa uma quantidade fixa sob a voz e o script mede a profundidade, a margem e o bombeamento), `blind.py` (comparação cega A/B) e `render.mjs --shutter` (motion blur por subquadros).

**Testes:** `python tests/run_all.py` gera os vídeos de teste com o FFmpeg numa pasta temporária, roda tudo e apaga a pasta.

**Licença:** MIT.
