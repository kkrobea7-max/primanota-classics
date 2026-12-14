// Note-synced 3D piano short: small characters hop across a keyboard and a
// key glows only at the moment a character lands on it.
//
// Everything on screen is a pure function of the time t passed to
// HOP.frame(t): no clocks, no unseeded randomness. render.mjs steps t one
// frame at a time and grabs the canvas, so the result is identical on a
// laptop and on a free GitHub runner (software WebGL, no GPU needed).
//
// The character is either the built-in original fairy or any .glb file
// (for example one made once with TripoSR / TRELLIS.2 / Hunyuan3D-2 from a
// drawing). A .glb is expected Y-up and facing +Z; `rotate` fixes others.

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

const BLACK_PC = new Set([1, 3, 6, 8, 10]);
const isBlack = (p) => BLACK_PC.has(((p % 12) + 12) % 12);

const WHITE_TOP_Z = 1.6;   // where a character stands on a white key
const BLACK_TOP_Z = -0.9;  // ... and on a black key
const BLACK_H = 0.38;      // black keys stand this far above the white tops
const LOOK_AHEAD = 0.18;   // camera aims slightly ahead of the action

// ── small deterministic helpers ─────────────────────────────────────────────

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const lerp = (a, b, k) => a + (b - a) * k;
const smooth = (x) => { x = clamp(x, 0, 1); return x * x * (3 - 2 * x); };
const easeOut = (x) => 1 - Math.pow(1 - clamp(x, 0, 1), 3);
const easeIn = (x) => Math.pow(clamp(x, 0, 1), 2);

function whiteIndex(p) {
  let n = 0;
  for (let q = 21; q < p; q++) if (!isBlack(q)) n++;
  return n;
}
function keyX(p) {
  return isBlack(p) ? whiteIndex(p - 1) + 0.5 : whiteIndex(p);
}
function landingPoint(p) {
  return isBlack(p)
    ? { x: keyX(p), y: BLACK_H, z: BLACK_TOP_Z }
    : { x: keyX(p), y: 0, z: WHITE_TOP_Z };
}
function pitchColour(p, l = 0.6) {
  // Each pitch class its own hue, walked by fifths (same as the quiz short).
  const h = ((p * 7) % 12) / 12;
  return new THREE.Color().setHSL(h, 0.8, l);
}

function glowTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d");
  const grad = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.25, "rgba(255,255,255,0.55)");
  grad.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

// ── characters ──────────────────────────────────────────────────────────────

const PALETTES = [
  { dress: 0xff7eb6, hair: 0x5a2d82, wing: 0xffc6f0, glow: 0xff9ad5 },
  { dress: 0x7ec8ff, hair: 0x2b3a67, wing: 0xc6f2ff, glow: 0x8fd8ff },
  { dress: 0xffd36e, hair: 0x7a3e1d, wing: 0xfff1b8, glow: 0xffe08a },
  { dress: 0x9cf0b0, hair: 0x1f5a45, wing: 0xd8ffe2, glow: 0xa6ffbf },
];

function wingShape() {
  const s = new THREE.Shape();
  s.moveTo(0, 0);
  s.bezierCurveTo(0.15, 0.35, 0.55, 0.55, 0.62, 0.3);
  s.bezierCurveTo(0.68, 0.1, 0.35, -0.05, 0, 0);
  s.moveTo(0, 0);
  return new THREE.ShapeGeometry(s, 16);
}

// The built-in character: an original little fairy made of primitives.
function makeFairy(pal) {
  const g = new THREE.Group();
  const mat = (c, extra = {}) =>
    new THREE.MeshStandardMaterial({ color: c, roughness: 0.55, ...extra });
  const skin = mat(0xffe0c7);

  const legGeo = new THREE.CylinderGeometry(0.035, 0.03, 0.3, 8);
  for (const sx of [-0.08, 0.08]) {
    const leg = new THREE.Mesh(legGeo, skin);
    leg.position.set(sx, 0.15, 0);
    g.add(leg);
  }
  const dress = new THREE.Mesh(new THREE.ConeGeometry(0.36, 0.62, 24, 1, true),
    mat(pal.dress, { side: THREE.DoubleSide }));
  dress.position.y = 0.58;
  g.add(dress);
  const torso = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.13, 0.26, 12),
    mat(pal.dress));
  torso.position.y = 0.92;
  g.add(torso);
  const armGeo = new THREE.CapsuleGeometry(0.03, 0.26, 4, 8);
  for (const sx of [-1, 1]) {
    const arm = new THREE.Mesh(armGeo, skin);
    arm.position.set(sx * 0.16, 0.86, 0.02);
    arm.rotation.z = sx * 0.55;
    g.add(arm);
  }
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.21, 24, 16), skin);
  head.position.y = 1.18;
  g.add(head);
  const hairMat = mat(pal.hair, { roughness: 0.8 });
  const hair = new THREE.Mesh(
    new THREE.SphereGeometry(0.225, 24, 16, 0, Math.PI * 2, 0, Math.PI * 0.55),
    hairMat);
  hair.position.set(0, 1.2, -0.02);
  hair.rotation.x = -0.25;
  g.add(hair);
  const bun = new THREE.Mesh(new THREE.SphereGeometry(0.1, 16, 12), hairMat);
  bun.position.set(0, 1.42, -0.1);
  g.add(bun);
  const eyeMat = mat(0x1b1430, { roughness: 0.3 });
  const eyeGeo = new THREE.SphereGeometry(0.028, 10, 8);
  for (const sx of [-0.075, 0.075]) {
    const eye = new THREE.Mesh(eyeGeo, eyeMat);
    eye.position.set(sx, 1.19, 0.19);
    g.add(eye);
  }
  const cheekMat = mat(0xff9fb0, { roughness: 0.9 });
  const cheekGeo = new THREE.SphereGeometry(0.03, 8, 6);
  for (const sx of [-0.12, 0.12]) {
    const c = new THREE.Mesh(cheekGeo, cheekMat);
    c.scale.set(1, 0.6, 0.4);
    c.position.set(sx, 1.13, 0.175);
    g.add(c);
  }

  // Wings: two on each side, hinged at the back.
  const wingMat = new THREE.MeshBasicMaterial({
    color: pal.wing, transparent: true, opacity: 0.6,
    side: THREE.DoubleSide, depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const geo = wingShape();
  const wings = [];
  for (const side of [-1, 1]) {
    const hinge = new THREE.Group();
    hinge.position.set(side * 0.04, 0.98, -0.12);
    for (const [sc, tilt] of [[1, 0.25], [0.7, -0.55]]) {
      const w = new THREE.Mesh(geo, wingMat);
      w.scale.set(side * sc, sc, sc);
      w.rotation.z = side * tilt;
      hinge.add(w);
    }
    g.add(hinge);
    wings.push({ hinge, side });
  }
  g.userData.wings = wings;
  return g;
}

// A .glb character, scaled to `height`, standing on y=0, centred on x/z.
function prepareModel(root, opts) {
  const r = (opts.rotate || [0, 0, 0]).map((d) => (d * Math.PI) / 180);
  root.rotation.set(r[0], r[1], r[2]);
  root.updateMatrixWorld(true);
  let box = new THREE.Box3().setFromObject(root);
  const size = box.getSize(new THREE.Vector3());
  const k = (opts.height || 1.4) / Math.max(size.y, 1e-6);
  root.scale.setScalar(k);
  root.updateMatrixWorld(true);
  box = new THREE.Box3().setFromObject(root);
  const c = box.getCenter(new THREE.Vector3());
  root.position.set(-c.x, -box.min.y, -c.z);
  root.traverse((o) => {
    if (o.isMesh && o.material) {
      // Image-to-3D models often ship flat-shaded vertex colours: give them
      // a soft, slightly self-lit look so they read well on a dark stage.
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      for (const m of mats) {
        if (m.color && m.vertexColors === false && o.geometry.attributes.color) {
          m.vertexColors = true;
        }
        if ("roughness" in m) m.roughness = Math.max(m.roughness, 0.6);
        if ("metalness" in m) m.metalness = Math.min(m.metalness, 0.1);
        m.needsUpdate = true;
      }
    }
  });
  const wrap = new THREE.Group();
  wrap.add(root);
  wrap.userData.wings = [];
  return wrap;
}

// ── motion ──────────────────────────────────────────────────────────────────

// Landings of one character, with the hop plan between them.
function planCharacter(landings, D) {
  const L = landings.map((n) => ({ ...n, ...landingPoint(n.pitch) }));
  const hops = [];
  for (let i = 0; i + 1 < L.length; i++) {
    const a = L[i], b = L[i + 1];
    const gap = b.t - a.t;
    const dur = gap >= 0.2 ? clamp(gap - 0.08, 0.15, 1.0) : Math.max(gap * 0.8, 0.05);
    hops.push({ a, b, gap, dur, take: b.t - dur, h: (0.25 + 2.0 * dur) * 0.85,
                crouch: gap >= 0.4 });
  }
  const first = L[0], last = L[L.length - 1];
  const flyIn = clamp(first.t - 0.05, 0.35, 1.0);
  const isFinal = D.final != null && Math.abs(last.t - D.final) < 0.05;
  const leaveAt = isFinal ? D.fadeStart + 0.35 : last.t + Math.min(0.5, Math.max(last.dur, 0.25));
  return { L, hops, first, last, flyIn, leaveAt, isFinal };
}

function charState(plan, t) {
  const { L, hops, first, last, flyIn, leaveAt } = plan;
  const s = { x: first.x, y: first.y, z: first.z, sy: 1, lean: 0, turn: 0,
              air: 0, visible: true, active: true };
  if (t < first.t) {
    const t0 = first.t - flyIn;
    if (t < t0) { s.visible = false; return s; }
    const u = (t - t0) / flyIn;
    const e = easeOut(u);
    s.x = lerp(first.x - 2.5, first.x, e);
    s.y = lerp(first.y + 6.5, first.y, e);
    s.z = lerp(first.z - 2.0, first.z, e);
    s.sy = 1.08; s.air = 1; s.lean = 0.25 * (1 - u); s.turn = 0.4 * (1 - u);
    return s;
  }
  if (t >= leaveAt) {
    const u = (t - leaveAt) / 1.1;
    if (u >= 1) { s.visible = false; return s; }
    const e = easeIn(u);
    s.x = last.x + 2.5 * e; s.y = last.y + 7 * e; s.z = last.z - 2 * e;
    s.sy = 1.08; s.air = 1; s.lean = -0.25 * u; s.turn = -0.4 * u;
    return s;
  }
  // Which segment are we in? (Few landings per character: linear scan.)
  let i = 0;
  while (i < hops.length && t >= hops[i].b.t) i++;
  if (i >= hops.length) {
    // Sitting on the last key until leaving.
    Object.assign(s, { x: last.x, y: last.y, z: last.z });
    s.sy = 1 - 0.22 * Math.exp(-(t - last.t) / 0.07);
    s.active = t - last.t < 0.6 || plan.isFinal;
    return s;
  }
  const hp = hops[i];
  const { a, b } = hp;
  if (t < hp.take) {
    // A character resting between far-apart moments may leave the frame;
    // the camera follows the ones that are about to play or just played.
    s.active = t - a.t < 0.6 || hp.take - t < 0.5;
    Object.assign(s, { x: a.x, y: a.y, z: a.z });
    s.sy = 1 - 0.22 * Math.exp(-(t - a.t) / 0.07);
    if (hp.crouch) s.sy -= 0.16 * smooth((t - (hp.take - 0.12)) / 0.12);
    s.turn = 0.25 * Math.sign(b.x - a.x) * smooth((t - (hp.take - 0.2)) / 0.2);
    return s;
  }
  const u = (t - hp.take) / hp.dur;
  s.x = lerp(a.x, b.x, u);
  s.z = lerp(a.z, b.z, u);
  s.y = lerp(a.y, b.y, u) + hp.h * 4 * u * (1 - u);
  s.sy = 1 + 0.12 * Math.sin(Math.PI * u);
  s.lean = clamp(-(b.x - a.x) / hp.dur * 0.035, -0.35, 0.35);
  s.turn = clamp((b.x - a.x) * 0.12, -0.6, 0.6);
  s.air = 1;
  return s;
}

// ── scene ───────────────────────────────────────────────────────────────────

const HOP = {};
window.HOP = HOP;

HOP.init = async function init(D) {
  const W = D.width, H = D.height;
  const renderer = new THREE.WebGLRenderer({ antialias: true,
    preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(W, H);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  document.body.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0x120c2a, 10, 40);
  const camera = new THREE.PerspectiveCamera(42, W / H, 0.1, 200);
  const glowTex = glowTexture();

  // Background gradient, drawn behind everything.
  const bgMat = new THREE.ShaderMaterial({
    uniforms: { top: { value: new THREE.Color() }, bottom: { value: new THREE.Color() } },
    vertexShader: "varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.9999, 1.0); }",
    fragmentShader: "uniform vec3 top; uniform vec3 bottom; varying vec2 vUv;" +
      "void main(){ gl_FragColor = vec4(mix(bottom, top, smoothstep(0.0, 1.0, vUv.y)), 1.0); }",
    depthWrite: false, depthTest: false,
  });
  const bg = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), bgMat);
  bg.frustumCulled = false;
  bg.renderOrder = -10;
  scene.add(bg);

  scene.add(new THREE.HemisphereLight(0xcfd8ff, 0x2a1838, 0.9));
  const key = new THREE.DirectionalLight(0xfff3e0, 1.6);
  key.position.set(-4, 10, 8);
  scene.add(key);
  scene.add(key.target);

  // Keyboard: all 88 keys, so wide camera pull-backs never show an edge.
  const keys = new Map();
  const whiteGeo = new THREE.BoxGeometry(0.94, 0.4, 6);
  const blackGeo = new THREE.BoxGeometry(0.56, 0.4, 3.8);
  for (let p = 21; p <= 108; p++) {
    const black = isBlack(p);
    const m = new THREE.MeshStandardMaterial({
      color: black ? 0x15131c : 0xf4f1ea, roughness: black ? 0.35 : 0.45,
      emissive: 0x000000,
    });
    const mesh = new THREE.Mesh(black ? blackGeo : whiteGeo, m);
    const baseY = black ? BLACK_H - 0.2 : -0.2;
    mesh.position.set(keyX(p), baseY, black ? -1.1 : 0);
    scene.add(mesh);
    const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex,
      color: pitchColour(p, 0.62), transparent: true, opacity: 0,
      depthWrite: false, blending: THREE.AdditiveBlending }));
    const lp = landingPoint(p);
    halo.position.set(lp.x, lp.y + 0.25, lp.z);
    scene.add(halo);
    keys.set(p, { mesh, halo, baseY, lp, colour: pitchColour(p, 0.55), env: [] });
  }
  // Gold rail behind the keys.
  const rail = new THREE.Mesh(new THREE.BoxGeometry(60, 0.5, 0.3),
    new THREE.MeshStandardMaterial({ color: 0xc9a253, metalness: 0.7, roughness: 0.3 }));
  rail.position.set(keyX(64), 0.35, -3.2);
  scene.add(rail);
  const body = new THREE.Mesh(new THREE.BoxGeometry(60, 1.2, 1.2),
    new THREE.MeshStandardMaterial({ color: 0x0c0a12, roughness: 0.3 }));
  body.position.set(keyX(64), 0.1, -3.9);
  scene.add(body);

  for (const n of D.notes) keys.get(n.pitch).env.push(n);

  // Characters.
  let template = null;
  if (D.character && D.character.url) {
    const gltf = await new GLTFLoader().loadAsync(D.character.url);
    template = gltf.scene;
    // Vertex colours from image-to-3D tools (trimesh exports) are sRGB
    // bytes; three.js reads COLOR_0 as linear, which washes them out.
    // Convert once here, before the template is cloned (clones share it).
    template.traverse((o) => {
      const col = o.isMesh && o.geometry.attributes.color;
      if (!col) return;
      const c = new THREE.Color();
      for (let i = 0; i < col.count; i++) {
        c.setRGB(col.getX(i), col.getY(i), col.getZ(i), THREE.SRGBColorSpace);
        col.setXYZ(i, c.r, c.g, c.b);
      }
      col.needsUpdate = true;
    });
  }
  const chars = [];
  for (let f = 0; f < D.fairies; f++) {
    const landings = D.notes.filter((n) => n.f === f).sort((a, b) => a.t - b.t);
    if (!landings.length) continue;
    const pal = PALETTES[f % PALETTES.length];
    const obj = template ? prepareModel(template.clone(true), D.character) : makeFairy(pal);
    const holder = new THREE.Group();
    holder.add(obj);
    const aura = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex,
      color: pal.glow, transparent: true, opacity: 0.5, depthWrite: false,
      blending: THREE.AdditiveBlending }));
    aura.scale.set(2.2, 2.2, 1);
    aura.position.y = 0.8;
    holder.add(aura);
    const light = new THREE.PointLight(pal.glow, 2.2, 4.5, 1.6);
    light.position.y = 0.9;
    holder.add(light);
    // A small depth offset per character so overlaps read clearly.
    const dz = (f % 2 ? -1 : 1) * 0.18 * Math.ceil(f / 2);
    scene.add(holder);
    chars.push({ holder, obj, aura, plan: planCharacter(landings, D), dz,
                 phase: f * 1.7 });
  }

  // Ambient dust and landing sparkles.
  const rnd = mulberry32(D.seed || 7);
  const N_DUST = 260;
  const dustBase = [];
  for (let i = 0; i < N_DUST; i++) {
    dustBase.push([rnd() * 70 - 5, rnd() * 9 + 0.3, rnd() * 14 - 8,
                   rnd() * Math.PI * 2, 0.2 + rnd() * 0.5]);
  }
  const dustGeo = new THREE.BufferGeometry();
  dustGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(N_DUST * 3), 3));
  const dust = new THREE.Points(dustGeo, new THREE.PointsMaterial({
    map: glowTex, size: 0.16, transparent: true, opacity: 0.75,
    color: 0xdcd2ff, depthWrite: false, blending: THREE.AdditiveBlending }));
  dust.frustumCulled = false;
  scene.add(dust);

  const SPARK_PER = 12, SPARK_MAX = 12 * 40;
  const sparkDirs = [];
  for (let i = 0; i < SPARK_PER; i++) {
    const a = (i / SPARK_PER) * Math.PI * 2 + rnd() * 0.4;
    sparkDirs.push([Math.cos(a) * (0.8 + rnd()), 1.2 + rnd() * 1.6, Math.sin(a) * (0.5 + rnd() * 0.6)]);
  }
  const sparkGeo = new THREE.BufferGeometry();
  sparkGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(SPARK_MAX * 3), 3));
  sparkGeo.setAttribute("color", new THREE.BufferAttribute(new Float32Array(SPARK_MAX * 3), 3));
  const sparks = new THREE.Points(sparkGeo, new THREE.PointsMaterial({
    map: glowTex, size: 0.22, vertexColors: true, transparent: true,
    depthWrite: false, blending: THREE.AdditiveBlending }));
  sparks.frustumCulled = false;
  scene.add(sparks);

  // Camera target: midpoint of the characters' extent, smoothed by a
  // symmetric window (still a pure function of t).
  function extentAt(t) {
    let lo = Infinity, hi = -Infinity, vlo = Infinity, vhi = -Infinity;
    for (const c of chars) {
      const s = charState(c.plan, t);
      if (!s.visible) continue;
      vlo = Math.min(vlo, s.x); vhi = Math.max(vhi, s.x);
      if (!s.active) continue;
      lo = Math.min(lo, s.x); hi = Math.max(hi, s.x);
    }
    if (lo === Infinity) { lo = vlo; hi = vhi; }
    if (lo === Infinity) { lo = hi = keyX(D.centre || 60); }
    return [lo, hi];
  }
  const D_MAX = 12;
  const onsets = D.notes.map((n) => n).sort((a, b) => a.t - b.t);
  function focusAt(t) {
    // Key of the most recent landing (or the first one before the start).
    let lo = 0, hi = onsets.length - 1, best = 0;
    while (lo <= hi) {
      const m = (lo + hi) >> 1;
      if (onsets[m].t <= t) { best = m; lo = m + 1; } else hi = m - 1;
    }
    return keyX(onsets[best].pitch);
  }
  function cameraAt(t) {
    let mid = 0, spread = 0, n = 0;  // eslint-disable-line prefer-const
    for (let k = -6; k <= 6; k++) {
      const w = 1 - Math.abs(k) / 7;
      const [lo, hi] = extentAt(t + LOOK_AHEAD + k * 0.08);
      mid += w * (lo + hi) / 2; spread += w * (hi - lo); n += w;
    }
    mid /= n; spread /= n;
    // Portrait frame: visible width ~0.43 x distance at this field of view.
    const d = clamp((spread + 3.2) / 0.43, 7.5, D_MAX);
    // If everyone does not fit, the key being played now always does.
    let focus = 0;
    n = 0;
    for (let k = -6; k <= 6; k++) {
      const w = 1 - Math.abs(k) / 7;
      focus += w * focusAt(t + LOOK_AHEAD + k * 0.035); n += w;
    }
    focus /= n;
    const half = 0.43 * d / 2 - 1.4;
    return { mid: lerp(focus, clamp(mid, focus - half, focus + half), 0.4), d };
  }

  HOP.frame = function frame(t) {
    // Background hue drifts cool blue -> purple -> magenta over the clip.
    const k = clamp(t / D.duration, 0, 1);
    const hue = 0.63 + 0.27 * smooth(k) + 0.015 * Math.sin(t * 0.7);
    bgMat.uniforms.top.value.setHSL(hue % 1, 0.55, 0.13);
    bgMat.uniforms.bottom.value.setHSL((hue + 0.05) % 1, 0.6, 0.06);
    scene.fog.color.setHSL((hue + 0.03) % 1, 0.5, 0.08);

    const cam = cameraAt(t);
    const drift = Math.sin(t * 0.35) * 0.35;
    // Steeper as the camera pulls back, so the keyboard keeps filling the
    // tall frame instead of shrinking to a thin strip.
    const tilt = 0.36 + 0.03 * (cam.d - 7.5);
    camera.position.set(cam.mid + drift, 2.2 + cam.d * tilt, 3.2 + cam.d * 0.92);
    camera.lookAt(cam.mid, 1.6 - 0.04 * (cam.d - 7.5), -0.6);
    scene.fog.near = cam.d * 0.95;
    scene.fog.far = cam.d * 3.2;
    key.position.set(cam.mid - 4, 10, 8);
    key.target.position.set(cam.mid, 0, 0);

    // Keys: glow and press only while a character has landed on them.
    for (const [, kk] of keys) {
      let glow = 0, press = 0;
      for (const n of kk.env) {
        const s = t - n.t;
        if (s < 0) continue;
        const decay = n.final ? 2.2 : clamp(n.dur, 0.35, 1.2);
        glow = Math.max(glow, Math.pow(Math.max(0, 1 - s / decay), 1.6));
        if (s < n.dur + 0.06) press = Math.max(press, 1 - smooth((s - n.dur) / 0.06));
      }
      kk.mesh.material.emissive.copy(kk.colour).multiplyScalar(glow * 1.4);
      kk.mesh.position.y = kk.baseY - 0.1 * press;
      kk.halo.material.opacity = glow * 0.9;
      const sc = 1.2 + 1.4 * glow;
      kk.halo.scale.set(sc, sc, 1);
      kk.halo.position.y = kk.lp.y + 0.25 - 0.1 * press;
    }

    // Characters.
    for (const c of chars) {
      const s = charState(c.plan, t);
      c.holder.visible = s.visible;
      if (!s.visible) continue;
      c.holder.position.set(s.x, s.y, s.z + c.dz);
      c.obj.scale.set(1 / Math.sqrt(s.sy), s.sy, 1 / Math.sqrt(s.sy));
      c.obj.rotation.set(0, s.turn, s.lean);
      const rate = s.air ? 16 : 5;
      const amp = s.air ? 0.7 : 0.25;
      for (const w of c.obj.userData.wings) {
        w.hinge.rotation.y = w.side * (0.35 + amp * (0.5 + 0.5 * Math.sin(t * rate + c.phase)));
      }
      c.aura.material.opacity = 0.32 + 0.12 * Math.sin(t * 3 + c.phase);
    }

    // Sparkles from each landing in the last 0.6 s.
    const pos = sparkGeo.attributes.position.array;
    const col = sparkGeo.attributes.color.array;
    let m = 0;
    for (const n of D.notes) {
      const s = t - n.t;
      if (s < 0 || s > 0.6 || m + SPARK_PER > SPARK_MAX) continue;
      const lp = landingPoint(n.pitch);
      const c = pitchColour(n.pitch, 0.7);
      const fade = 1 - s / 0.6;
      for (const d of sparkDirs) {
        pos[m * 3] = lp.x + d[0] * s * 1.6;
        pos[m * 3 + 1] = lp.y + 0.1 + d[1] * s - 2.2 * s * s;
        pos[m * 3 + 2] = lp.z + d[2] * s * 1.6;
        col[m * 3] = c.r * fade; col[m * 3 + 1] = c.g * fade; col[m * 3 + 2] = c.b * fade;
        m++;
      }
    }
    sparkGeo.setDrawRange(0, m);
    sparkGeo.attributes.position.needsUpdate = true;
    sparkGeo.attributes.color.needsUpdate = true;

    const dp = dustGeo.attributes.position.array;
    for (let i = 0; i < N_DUST; i++) {
      const b = dustBase[i];
      dp[i * 3] = b[0] + Math.sin(t * b[4] + b[3]) * 0.6;
      dp[i * 3 + 1] = b[1] + ((t * b[4] * 0.3) % 1) * 0.8 + Math.sin(t * 0.9 + b[3]) * 0.2;
      dp[i * 3 + 2] = b[2] + Math.cos(t * b[4] + b[3]) * 0.4;
    }
    dustGeo.attributes.position.needsUpdate = true;

    renderer.render(scene, camera);
  };

  // Character check: the first character alone on a plain background,
  // seen from the front (yaw 0) or turned, to check a .glb's orientation.
  // Also used to draw the built-in fairy as a source image for image-to-3D.
  HOP.portrait = function portrait(yawDeg, plain) {
    const c = chars[0];
    scene.traverse((o) => { if (o.isMesh || o.isSprite || o.isPoints) o.visible = false; });
    c.holder.traverse((o) => { o.visible = true; });
    c.aura.visible = !plain;
    c.holder.position.set(0, 0, 0);
    c.obj.scale.set(1, 1, 1);
    c.obj.rotation.set(0, (yawDeg * Math.PI) / 180, 0);
    for (const w of c.obj.userData.wings) w.hinge.rotation.y = w.side * 0.6;
    scene.fog = null;
    renderer.toneMapping = THREE.NoToneMapping;
    scene.background = new THREE.Color(plain ? 0xffffff : 0x1a1433);
    camera.fov = 30;
    camera.aspect = W / H;
    camera.updateProjectionMatrix();
    camera.position.set(0, 0.75, 4.2);
    camera.lookAt(0, 0.72, 0);
    renderer.render(scene, camera);
  };

  HOP.grab = (quality) => renderer.domElement.toDataURL("image/jpeg", quality);
  return { characters: chars.length };
};

window.HOP_READY = true;
