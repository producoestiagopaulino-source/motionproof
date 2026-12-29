#!/usr/bin/env node
// stills.mjs - draft stills of a Remotion film at the instants where it breaks, BEFORE the full render.
//
// Usage (run from the Remotion project folder, so its node_modules are used):
//   node stills.mjs <entry.ts> <CompositionId> --out DIR [--cues cues.json] [--contract contrato.json]
//                   [--times 0.5,3.2] [--frames 0,15] [--scale 0.5] [--props props.json]
//
// Why: in the reviewed film every layout defect (a pencil under a caption, a post-it on the badge, two captions on top of
// each other, a title over the phone, a black frame where the logo clip enters) was found only after a full render, audio
// mix, master and contract pass, five times over. Stills at the risky instants show all of them in about a minute.
// Frames taken: 0 and the last frame; for each cue of cues.json (every layer): one frame before, the cue frame, +2 and +6
// frames (the entry); each span edge of the contract; --times / --frames. One bundle and one browser for all of them; the
// bundle is deleted at the end. Writes DIR/f<frame>.jpg, DIR/sheet.jpg (6 per row, in time order) and DIR/index.json.
// Then: describe every still in one sentence and run the layout checklist of references/contrato.md on them.
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const argv = process.argv.slice(2);
const opt = (k, d) => {
  const i = argv.indexOf(k);
  return i >= 0 ? argv[i + 1] : d;
};
const pos = argv.filter((a, i) => !a.startsWith("--") && !(i > 0 && argv[i - 1].startsWith("--")));
if (pos.length < 2 || !opt("--out")) {
  console.error("usage: node stills.mjs <entry> <CompositionId> --out DIR [--cues f] [--contract f] [--times s,..] [--frames n,..] [--scale 0.5]");
  process.exit(2);
}
const [entry, compId] = pos;
const out = path.resolve(opt("--out"));
const scale = Number(opt("--scale", "0.5"));
const req = createRequire(path.join(process.cwd(), "package.json"));
let bundler, renderer;
try {
  bundler = req("@remotion/bundler");
  renderer = req("@remotion/renderer");
} catch (e) {
  console.error("error: run this from the Remotion project folder (needs @remotion/bundler and @remotion/renderer): " + e.message);
  process.exit(2);
}
const readJson = (p) => {
  const b = fs.readFileSync(p);          // UTF-8 or UTF-16, with or without a BOM (PowerShell 5 writes UTF-16), as contrato.py reads it
  const enc = b[0] === 0xfe || b[0] === 0 ? "utf-16be" : b[0] === 0xff || b[1] === 0 ? "utf-16le" : "utf-8";
  return JSON.parse(new TextDecoder(enc).decode(b));
};
const inputProps = opt("--props") ? readJson(opt("--props")) : {};

fs.mkdirSync(out, { recursive: true });
const t0 = Date.now();
const bundleDir = fs.mkdtempSync(path.join(os.tmpdir(), "mp-stills-"));
let browser;
try {
  const serveUrl = await bundler.bundle({ entryPoint: path.resolve(entry), outDir: bundleDir, enableCaching: true });
  const tb = Date.now();
  browser = await renderer.openBrowser("chrome");
  const comp = await renderer.selectComposition({ serveUrl, id: compId, inputProps, puppeteerInstance: browser });
  const fps = comp.fps, last = comp.durationInFrames - 1;
  const want = new Map(); // frame -> reason
  const add = (f, why) => {
    f = Math.max(0, Math.min(last, Math.round(f)));
    if (!want.has(f)) want.set(f, why);
  };
  add(0, "first frame");
  add(last, "last frame");
  if (opt("--cues")) {
    for (const [layer, items] of Object.entries(readJson(opt("--cues")))) {
      if (!Array.isArray(items)) continue;
      for (const c of items) {
        if (typeof c?.t !== "number") continue;
        const f = c.t * fps, k = `${layer} ${c.kind ?? ""}`.trim();
        add(f - 1, `${k} -1f`); add(f, k); add(f + 2, `${k} +2f`); add(f + 6, `${k} +6f`);
      }
    }
  }
  if (opt("--contract")) {
    for (const s of readJson(opt("--contract")).spans ?? []) {
      add(s.from * fps, `span ${s.name} start`);
      add(s.to * fps - 1, `span ${s.name} end`);
    }
  }
  for (const s of (opt("--times", "") || "").split(",").filter(Boolean)) add(Number(s) * fps, "time " + s);
  for (const s of (opt("--frames", "") || "").split(",").filter(Boolean)) add(Number(s), "frame " + s);
  const frames = [...want.keys()].sort((a, b) => a - b);
  const index = [];
  for (const f of frames) {
    const file = path.join(out, `f${String(f).padStart(5, "0")}.jpg`);
    await renderer.renderStill({ composition: comp, serveUrl, output: file, frame: f, scale, imageFormat: "jpeg", jpegQuality: 85, inputProps, puppeteerInstance: browser });
    index.push({ frame: f, t: +(f / fps).toFixed(3), why: want.get(f), file: path.basename(file) });
  }
  fs.writeFileSync(path.join(out, "index.json"), JSON.stringify({ composition: compId, fps, frames: comp.durationInFrames, stills: index }, null, 1));
  const cols = 6, rows = Math.ceil(frames.length / cols);
  try {
    const list = path.join(out, "sheet-list.txt");
    fs.writeFileSync(list, index.map((x) => `file '${path.join(out, x.file).replace(/\\/g, "/")}'`).join("\n"));
    execFileSync("ffmpeg", ["-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", list, "-vf", `scale=240:-2,tile=${cols}x${rows}:padding=6:color=0x202020`, "-frames:v", "1", path.join(out, "sheet.jpg")]);
    fs.unlinkSync(list);
  } catch (e) {
    console.error("note: sheet not built (" + e.message.split("\n")[0] + "); the stills are there");
  }
  for (const x of index) console.log(`f${x.frame}\t${x.t.toFixed(2)} s\t${x.why}`);
  console.log(`${index.length} stills in ${out} (bundle ${((tb - t0) / 1000).toFixed(0)} s, stills ${((Date.now() - tb) / 1000).toFixed(0)} s)`);
  console.log(`sheet ${path.join(out, "sheet.jpg")}`);
} finally {
  if (browser) await browser.close({ silent: true }).catch(() => {});
  fs.rmSync(bundleDir, { recursive: true, force: true });
}
