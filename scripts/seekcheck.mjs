#!/usr/bin/env node
// seekcheck.mjs - is every frame a pure function of time? Seeks to the same instants in three different orders
// (forward, backward, shuffled) and compares the pixels. A frame that depends on the path taken to reach it
// (an animation that integrates, a counter, Math.random, a video that lags) renders differently in a
// frame-by-frame render than in the preview, and breaks shutter subframes. Works for kit.js, HyperFrames/GSAP and CSS/WAAPI pages.
//
// Usage: node seekcheck.mjs <film.html> [--times 0,1.5,3] [--count 8] [--width W --height H] [--duration S] [--json]
// Default times: --count (8) instants spread over the film, always including 0 and the last frame.
// Gate S1 seek purity: PASS when the three orders give the same picture at every instant: PSNR of at least --psnr dB (default 80,
// which tolerates a few pixels off by one level: a real film showed 116 dB between its cold first frame and a later one;
// a block moved by 3 px is about 25 dB). Exit 0 pass, 1 fail, 2 bad usage.
// Blind spot: it proves the page is repeatable on this browser and machine; it does not see differences between
// browsers or GPUs, and an effect driven by wall-clock time that happens to be quiet at the sampled instants.
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { launch, parseArgs, toUrl, PAGE_HELPERS } from './cdp.mjs';

let pos, opt;
try {
  ({ pos, opt } = parseArgs(process.argv.slice(2), { times: 's', count: 's', width: 's', height: 's', duration: 's', psnr: 's', json: 'bool', help: 'bool' }));
} catch (e) { console.error('error: ' + e.message); process.exit(2); }
if (opt.help || !pos[0]) { console.log('node seekcheck.mjs <film.html> [--times t,t] [--count 8] [--width W --height H] [--duration S] [--psnr 80] [--json]'); process.exit(opt.help ? 0 : 2); }
const num = (v, d) => { if (v === undefined) return d; const n = Number(v); if (!Number.isFinite(n)) { console.error('error: not a number: ' + v); process.exit(2); } return n; };

let br, code = 0;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'motionproof-seek-'));
const minPsnr = num(opt.psnr, 80);
const psnr = (a, b) => {
  const r = spawnSync('ffmpeg', ['-hide_banner', '-i', a, '-i', b, '-lavfi', 'psnr', '-f', 'null', '-'], { encoding: 'utf8' });
  const m = /average:(inf|[\d.]+)/.exec(r.stderr || '');
  if (!m) throw new Error('ffmpeg psnr failed: ' + (r.stderr || '').slice(-300));
  return m[1] === 'inf' ? Infinity : Number(m[1]);
};
try {
  br = await launch({ width: 1920, height: 1080 });
  const { page } = br;
  await page.goto(toUrl(pos[0]));
  await page.eval(PAGE_HELPERS);
  await page.eval('window.__mpPrepare()');
  const info = await page.eval('window.__mpInfo()');
  const dur = num(opt.duration, info.duration || 0);
  if (!(dur > 0)) throw new Error('duration unknown: set window.__duration or pass --duration');
  await page.viewport(Math.round(num(opt.width, info.width || 1920)), Math.round(num(opt.height, info.height || 1080)));
  let times;
  if (opt.times) times = opt.times.split(',').map(Number).filter((n) => Number.isFinite(n) && n >= 0 && n <= dur);
  else {
    const c = Math.max(3, Math.round(num(opt.count, 8)));
    times = Array.from({ length: c }, (_, i) => +(Math.min(dur - 1 / 30, (dur * i) / (c - 1))).toFixed(4));
  }
  times = [...new Set(times)];
  if (times.length < 2) throw new Error('need at least 2 instants');
  let seed = 12345; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  const shuffled = [...times].sort(() => rnd() - 0.5);
  const orders = { forward: times, backward: [...times].reverse(), shuffled };
  const hashes = {};
  for (const [name, list] of Object.entries(orders)) {
    for (const t of list) {
      await page.eval(`window.__mpSeek(${t})`);
      const f = path.join(tmp, `${name}-${t}.png`);
      fs.writeFileSync(f, await page.shot('png'));
      (hashes[t] ||= {})[name] = f;
    }
  }
  const score = {};
  for (const t of times) score[t] = Math.min(psnr(hashes[t].forward, hashes[t].backward), psnr(hashes[t].forward, hashes[t].shuffled));
  const bad = times.filter((t) => score[t] < minPsnr);
  const worst = Math.min(...Object.values(score));
  const res = { film: pos[0], instants: times, impure: bad, psnr: Object.fromEntries(Object.entries(score).map(([t, v]) => [t, Number.isFinite(v) ? +v.toFixed(1) : 'identical'])), status: bad.length ? 'FAIL' : 'PASS' };
  if (opt.json) console.log(JSON.stringify(res, null, 1));
  else {
    console.log(`S1 seek purity  ${res.status}  ${times.length} instants x 3 orders` + (bad.length ? `; frame depends on the path at t = ${bad.map((t) => `${t} (${score[t].toFixed(1)} dB)`).join(', ')} s` : Number.isFinite(worst) ? `; worst instant ${worst.toFixed(1)} dB (min ${minPsnr})` : '; every instant identical in forward, backward and shuffled order'));
    if (bad.length) console.log('fix: make every animated value a function of t alone (no += per call, no Math.random/Date.now/performance.now, no state kept between seeks).');
  }
  if (bad.length) code = 1;
} catch (e) { console.error('error: ' + e.message); code = 1; }
finally { if (br) await br.close(); fs.rmSync(tmp, { recursive: true, force: true }); }
process.exit(code);
