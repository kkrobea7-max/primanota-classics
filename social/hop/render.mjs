// Render scene.js frame by frame in headless Chromium and pipe JPEG frames
// to ffmpeg. Software WebGL is enough, so this runs on CPU-only machines
// such as GitHub's free runners.
//
//   node render.mjs --data work/scene.json --out work/video.mp4
//   node render.mjs --data work/scene.json --stills 3.2,9.8 --out work/still
//
// Files next to --data (for example character.glb) are served under /work/.

import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { dirname, extname, join, normalize, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const args = Object.fromEntries(process.argv.slice(2).reduce((acc, a, i, all) => {
  if (a.startsWith("--")) acc.push([a.slice(2), all[i + 1]?.startsWith("--") ? true : all[i + 1] ?? true]);
  return acc;
}, []));
const dataPath = resolve(args.data);
const WORK = dirname(dataPath);
const data = JSON.parse(await readFile(dataPath, "utf8"));

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript",
  ".json": "application/json", ".glb": "model/gltf-binary", ".gltf": "model/gltf+json",
  ".png": "image/png", ".jpg": "image/jpeg", ".bin": "application/octet-stream" };

const server = createServer(async (req, res) => {
  const url = decodeURIComponent(req.url.split("?")[0]);
  const [root, rel] = url.startsWith("/work/") ? [WORK, url.slice(6)] : [HERE, url.slice(1)];
  const path = normalize(join(root, rel));
  if (!path.startsWith(root)) { res.writeHead(403).end(); return; }
  try {
    const body = await readFile(path);
    res.writeHead(200, { "content-type": TYPES[extname(path)] || "application/octet-stream" });
    res.end(body);
  } catch { res.writeHead(404).end(); }
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}`;

const browser = await chromium.launch({
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
});
const page = await browser.newPage({ viewport: { width: data.width, height: data.height } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
await page.goto(`${base}/scene.html`);
await page.waitForFunction(() => window.HOP_READY === true, null, { timeout: 60000 });
const info = await page.evaluate((d) => window.HOP.init(d), data);
if (errors.length) { console.error(errors.join("\n")); process.exit(1); }
console.error(`scene ready: ${info.characters} character(s)`);

const grab = async (t, q) => {
  const url = await page.evaluate(([t, q]) => { window.HOP.frame(t); return window.HOP.grab(q); }, [t, q]);
  return Buffer.from(url.slice(url.indexOf(",") + 1), "base64");
};

if (args.portrait) {
  // --portrait 0,90,180 [--plain]: character checks, PNG
  const { writeFile } = await import("node:fs/promises");
  for (const s of String(args.portrait).split(",")) {
    const url = await page.evaluate(([y, p]) => { window.HOP.portrait(y, p); return document.querySelector("canvas").toDataURL("image/png"); }, [Number(s), Boolean(args.plain)]);
    const f = `${args.out}_yaw${s}.png`;
    await writeFile(f, Buffer.from(url.slice(url.indexOf(",") + 1), "base64"));
    console.log(f);
  }
} else if (args.stills) {
  const { writeFile } = await import("node:fs/promises");
  for (const s of String(args.stills).split(",")) {
    const t = Number(s);
    const f = `${args.out}_${t.toFixed(2)}.jpg`;
    await writeFile(f, await grab(t, 0.92));
    console.log(f);
  }
} else {
  const fps = data.fps;
  const total = Math.round(data.duration * fps);
  const from = Number(args.from ?? 0), to = Number(args.to ?? total);
  const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg",
    "-framerate", String(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
    "-pix_fmt", "yuv420p", "-r", String(fps), args.out], { stdio: ["pipe", "inherit", "inherit"] });
  const started = Date.now();
  for (let i = from; i < to; i++) {
    const buf = await grab(i / fps, 0.93);
    if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
    if (i % 60 === 0) {
      const sec = (Date.now() - started) / 1000;
      console.error(`frame ${i}/${to} (${(sec / Math.max(1, i - from + 1)).toFixed(2)} s/frame)`);
    }
  }
  ff.stdin.end();
  const code = await new Promise((r) => ff.on("close", r));
  if (code !== 0) { console.error("ffmpeg failed"); process.exit(1); }
}
if (errors.length) { console.error(errors.join("\n")); process.exit(1); }
await browser.close();
server.close();
