import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { GLTFExporter } from "three/examples/jsm/exporters/GLTFExporter.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { buildHouse, GROUP_OF, sunDir, wallSignature, type FinishKind, type HouseGeometry } from "../house3d";
import { fixCar } from "../carFix";
import { useLang } from "../i18n";
import { FLOOR_ML } from "./Gallery";
import type { Derived, Model, XY } from "../types";

export interface Look { wall: string; roof: string; floor: string; cladding?: boolean; model?: boolean; glass?: string }  // model: all white, like an architect's card model  // cladding: stone / timber on the road-facing walls
// plain plaster by default: rubble-stone cladding over the front read as "blocks"; it is one of the schemes instead
export const DEFAULT_LOOK: Look = { wall: "#f4f3ef", roof: "#353a40", floor: "#d6d1c8", cladding: false };
// colour schemes seen on Kerala houses (preview only); the first is the default
export const SCHEMES: { key: "schemePlain" | "schemeTraditional" | "schemeNewGen" | "schemeLaterite" | "schemePastel" | "schemeClad" | "schemeModel" | "schemeFuturistic"; look: Look }[] = [
  { key: "schemePlain", look: DEFAULT_LOOK },
  { key: "schemeClad", look: { ...DEFAULT_LOOK, cladding: true } },
  { key: "schemeNewGen", look: { wall: "#dfe1e3", roof: "#2f343a", floor: "#c4c7ca" } },
  { key: "schemeTraditional", look: { wall: "#efe9df", roof: "#9a4a32", floor: "#c9c2b6" } },
  { key: "schemeLaterite", look: { wall: "#b5603f", roof: "#5a3a2e", floor: "#c9b8a6" } },
  { key: "schemePastel", look: { wall: "#ebe2d2", roof: "#5e6b62", floor: "#d8cfbf" } },
  { key: "schemeModel", look: { wall: "#f6f4ef", roof: "#e0dcd4", floor: "#e0dcd4", model: true } },
  { key: "schemeFuturistic", look: { wall: "#f3f3f1", roof: "#2b2e33", floor: "#cfd0cf", cladding: true, glass: "#22282e" } },
];
// the architect's model: walls and everything standing in matte white, floors, roofs and the ground a shade greyer (so a
// terrace floor still reads apart from its parapet), glass pale grey
const MODEL_MATS = {
  white: new THREE.MeshStandardMaterial({ color: "#f6f4ef", roughness: 0.95 }),
  flat: new THREE.MeshStandardMaterial({ color: "#dedad2", roughness: 0.95 }),
  glass: new THREE.MeshStandardMaterial({ color: "#b9bfc3", roughness: 0.3, transparent: true, opacity: 0.7 }),
};
const MODEL_FLAT = new Set(["roof", "roof-slab", "finish", "slab", "plinth", "step", "landing", "yard", "road", "drive", "mark", "ground"]);
function whiteModel(root: THREE.Object3D) {
  root.traverse((o) => {
    if (!(o instanceof THREE.Mesh)) return;
    const k = o.userData.kind as string | undefined;
    o.material = k === "glass" ? MODEL_MATS.glass : k && MODEL_FLAT.has(k) ? MODEL_MATS.flat : MODEL_MATS.white;
  });
}
// the scheme chosen last (Easy mode's Colours panel, the pictures page, the board): one choice for every view
export const storedScheme = () => { try { const n = Number(localStorage.getItem("kbp.scheme")); return n >= 0 && n < SCHEMES.length ? n : 0; } catch { return 0; } };
export const storeScheme = (i: number) => { try { localStorage.setItem("kbp.scheme", String(i)); } catch { /* private window */ } };
// the furniture models' own colours (coral fabric, orange wood) read as dated: neutral fabric and light oak instead
const MODEL_RECOLOUR: Record<string, string> = { carpet: "#8f949a", wood: "#c3a27c" };
type Group3D = "furniture" | "car" | "services" | "lights" | "trees";
export type Style3D = "real" | "zones" | "exploded";
// concept diagram colours: who uses the space
const ZONE: Record<string, { colour: string; key: "zonePublic" | "zonePrivate" | "zoneService" | "zoneMove" }> = {
  living: { colour: "#e9b949", key: "zonePublic" }, dining: { colour: "#e9b949", key: "zonePublic" }, sitout: { colour: "#e9b949", key: "zonePublic" },
  prayer: { colour: "#e9b949", key: "zonePublic" }, bedroom: { colour: "#5b8fd6", key: "zonePrivate" }, study: { colour: "#5b8fd6", key: "zonePrivate" },
  kitchen: { colour: "#4fae7b", key: "zoneService" }, work_area: { colour: "#4fae7b", key: "zoneService" }, bath: { colour: "#4fae7b", key: "zoneService" },
  store: { colour: "#4fae7b", key: "zoneService" }, passage: { colour: "#a7adb4", key: "zoneMove" }, staircase: { colour: "#a7adb4", key: "zoneMove" },
  car_porch: { colour: "#a7adb4", key: "zoneMove" }, other: { colour: "#a7adb4", key: "zoneMove" },
};
const EXPLODE = 3.2; // metres between floors in the exploded view

// furniture and car models (Kenney, CC0; see public/models/LICENSE.txt), loaded once per page
const MODELS = new Map<string, THREE.Object3D>();
async function loadModels(names: string[]): Promise<Map<string, THREE.Object3D> | null> {
  const loader = new GLTFLoader();
  const missing = names.filter((n) => !MODELS.has(n));
  const got = await Promise.allSettled(missing.map((n) => loader.loadAsync(`${import.meta.env.BASE_URL}models/${n}.glb`)));
  got.forEach((r, i) => {
    if (r.status !== "fulfilled") return;
    r.value.scene.traverse((o) => {
      const m = (o as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined;
      if (m?.name && MODEL_RECOLOUR[m.name] && missing[i] !== "car") m.color.set(MODEL_RECOLOUR[m.name]);
    });
    if (missing[i] === "car") fixCar(r.value.scene);  // lit headlamps, red tail lamps, no interior behind the grille
    MODELS.set(missing[i], r.value.scene);
  });
  // all or nothing for the furniture (the plain boxes stay until every model is in); the car is optional: without
  // models/car.glb the app draws its own car
  return names.filter((n) => n !== "car").every((n) => MODELS.has(n)) ? MODELS : null;
}


/** A family hatchback drawn in code (no model file needed): a body with rounded shoulders and wheel arches, a narrower
 *  cabin with pillars and roof, door lines, alloy wheels, lamps, bumpers and white number plates. Metres, front at +z. */
function carMesh(b: HouseGeometry["boxes"][number]): THREE.Object3D {
  const L = 4.4, Wd = 1.78, cabinW = Wd - 0.26;  // the cabin is narrower than the body, as on a real car
  const shape = (pts: [number, number][]) => new THREE.Shape(pts.map(([z, y]) => new THREE.Vector2(z, y)));
  const extrude = (pts: [number, number][], w: number, mat: THREE.Material, bevel = 0) => {  // bevel: rounded edges (m)
    const g = new THREE.ExtrudeGeometry(shape(pts), { depth: w - 2 * bevel, bevelEnabled: bevel > 0, bevelThickness: bevel, bevelSize: bevel * 0.8, bevelSegments: 4, curveSegments: 12 });
    g.translate(0, 0, -(w - 2 * bevel) / 2);
    const m = new THREE.Mesh(g, mat);
    m.rotation.y = -Math.PI / 2;  // profile length -> +z (front), extrusion -> across the car
    return m;
  };
  const box = (w: number, h: number, d: number, mat: THREE.Material, x: number, y: number, z: number, tilt = 0) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
    m.position.set(x, y, z);
    m.rotation.x = tilt;
    inner.add(m);
    return m;
  };
  const paint = new THREE.MeshStandardMaterial({ color: "#2e5a8a", metalness: 0.6, roughness: 0.3 });
  const glass = new THREE.MeshStandardMaterial({ color: "#1d2630", metalness: 0.5, roughness: 0.06 });
  const black = new THREE.MeshStandardMaterial({ color: "#161616", roughness: 0.85 });
  const trim = new THREE.MeshStandardMaterial({ color: "#2a2c2e", roughness: 0.6 });
  const chrome = new THREE.MeshStandardMaterial({ color: "#d9dde1", metalness: 0.9, roughness: 0.2 });
  const alloy = new THREE.MeshStandardMaterial({ color: "#b9bec4", metalness: 0.8, roughness: 0.3 });
  const plate = new THREE.MeshStandardMaterial({ color: "#f4f4f0", roughness: 0.5 });
  const inner = new THREE.Group();
  // body to the window line, with the wheel arches cut out of its side profile
  const AX = 1.38, R = 0.43, base = 0.3;
  const arch = (zc: number): [number, number][] => Array.from({ length: 13 }, (_, i) => {
    const a = (i / 12) * Math.PI;  // front of the arch to its back, over the top
    return [zc + R * Math.cos(a), 0.34 + R * Math.sin(a)];
  });
  // outline: up the front, back along the top, down the back, then forwards along the bottom, over each wheel (back end first)
  inner.add(extrude([[2.2, base], [2.23, 0.6], [2.12, 0.8], [1.95, 0.88], [1.05, 0.99], [-1.55, 0.99], [-2.1, 0.93], [-2.24, 0.66], [-2.2, base],
    ...arch(-AX).reverse(), ...arch(AX).reverse()], Wd, paint, 0.1));
  // cabin: tinted glass all round, narrower than the body; then the roof, the pillars and a dark trim under the windows
  inner.add(extrude([[-1.52, 0.98], [-1.04, 1.4], [0.27, 1.45], [1.02, 0.99]], cabinW, glass, 0.04));
  inner.add(extrude([[-1.1, 1.355], [-1.0, 1.465], [0.3, 1.49], [0.42, 1.375]], cabinW + 0.02, paint, 0.03));
  const slope = (z0: number, y0: number, z1: number, y1: number, x: number) =>  // a pillar along a sloping glass edge
    box(0.07, 0.06, Math.hypot(z1 - z0, y1 - y0), paint, x, (y0 + y1) / 2, (z0 + z1) / 2, -Math.atan2(y1 - y0, z1 - z0));
  for (const s of [-1, 1]) {
    const x = s * (cabinW / 2 - 0.02);
    slope(1.02, 0.99, 0.27, 1.45, x);   // A pillar, along the windscreen
    slope(-1.52, 0.98, -1.04, 1.4, x);  // C pillar, along the rear window
    box(0.06, 0.44, 0.1, paint, x, 1.19, -0.3);  // B pillar, between the doors
    box(0.02, 0.035, 2.5, trim, s * (cabinW / 2 + 0.005), 1.0, -0.25);  // window line
    for (const z of [0.98, -0.3, -1.28]) box(0.004, 0.56, 0.008, black, s * (Wd / 2 + 0.002), 0.67, z);  // door lines
    for (const z of [0.32, -0.88]) box(0.02, 0.03, 0.14, chrome, s * (Wd / 2 + 0.008), 0.86, z);  // door handles
    const mirror = box(0.16, 0.1, 0.18, paint, s * (cabinW / 2 + 0.12), 1.04, 0.88);
    mirror.rotation.y = s * 0.15;
  }
  // wheels: tyre, alloy rim with a dark centre and a cap, in the arches
  for (const z of [-AX, AX]) for (const s of [-1, 1]) {
    const x = s * (Wd / 2 - 0.13);
    const wheel = (r: number, w: number, mat: THREE.Material, dx: number, seg = 28) => {
      const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, w, seg), mat);
      m.rotation.z = Math.PI / 2;
      m.position.set(x + s * dx, 0.34, z);
      inner.add(m);
    };
    wheel(0.335, 0.23, black, 0);
    wheel(0.225, 0.02, alloy, 0.11);
    wheel(0.15, 0.022, trim, 0.115, 5);  // five-sided dark centre: reads as spokes from a distance
    wheel(0.055, 0.03, chrome, 0.125, 12);
  }
  // front and back: lamps, grille, bumpers, number plates
  for (const s of [-1, 1]) {
    box(0.42, 0.11, 0.06, new THREE.MeshStandardMaterial({ color: "#f4f6f8", emissive: "#ffffff", emissiveIntensity: 0.45 }), s * 0.58, 0.74, 2.17);
    box(0.4, 0.1, 0.06, new THREE.MeshStandardMaterial({ color: "#8b1414", emissive: "#5a0000", emissiveIntensity: 0.6 }), s * 0.6, 0.84, -2.21);
  }
  box(0.82, 0.16, 0.05, black, 0, 0.6, 2.21);
  box(0.82, 0.02, 0.055, chrome, 0, 0.69, 2.215);
  box(Wd - 0.12, 0.11, 0.09, trim, 0, 0.36, 2.2);
  box(Wd - 0.12, 0.11, 0.09, trim, 0, 0.36, -2.2);
  box(0.52, 0.12, 0.02, plate, 0, 0.47, 2.25);
  box(0.52, 0.12, 0.02, plate, 0, 0.6, -2.255);
  const len = Math.hypot(b.b[0] - b.a[0], b.b[1] - b.a[1]) * MM;
  inner.scale.set(len / Wd, 1, (b.thickness * MM) / L);
  const outer = new THREE.Group();
  outer.add(inner);
  outer.position.set(((b.a[0] + b.b[0]) / 2) * MM, b.z0 * MM, (-(b.a[1] + b.b[1]) / 2) * MM);
  const f = b.face ?? [0, 1];
  outer.rotation.y = Math.atan2(f[0], -f[1]);
  outer.traverse((o) => { o.userData.kind = "car"; if (o instanceof THREE.Mesh) { o.castShadow = true; o.receiveShadow = true; } });
  return outer;
}

/** A coconut frond: a drooping midrib with narrow leaflets hanging from both sides (one double-sided mesh). */
function frondGeometry(len: number, droop: number): THREE.BufferGeometry {
  const pos: number[] = [];
  const N = 16;
  const P = (t: number): [number, number] => [len * t, len * (0.35 * t - droop * t * t)];  // along x, up y
  for (let i = 0; i < N; i++) {
    const t0 = i / N, t1 = (i + 1) / N;
    const [x0, y0] = P(t0), [x1, y1] = P(t1);
    const l = 0.15 + 0.85 * Math.sin(Math.PI * Math.min(1, t0 * 1.15));  // leaflets longest in the middle
    for (const side of [-1, 1]) {
      const tip: [number, number, number] = [x0 + 0.25 * l, y0 - 0.45 * l, side * 0.75 * l];
      pos.push(x0, y0, 0, x1, y1, 0, ...tip);
      pos.push(x1, y1, 0, tip[0] + (x1 - x0), tip[1] + (y1 - y0), tip[2], ...tip);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.computeVertexNormals();
  return g;
}

/** A tree from the site model: coconut palm, mango (shade) or frangipani (small, flowering). Varies a little with its position. */
function treeMesh(t: HouseGeometry["trees"][number]): THREE.Object3D {
  const p = t.at;
  const rnd = (k: number) => { const v = Math.sin(p[0] * 12.9898 + p[1] * 78.233 + k * 37.719) * 43758.5453; return v - Math.floor(v); };
  const grp = new THREE.Group();
  const bark = new THREE.MeshStandardMaterial({ color: t.kind === "coconut" ? "#8a7760" : "#5e4a3a", roughness: 1 });
  const h = (t.height * MM) * (0.85 + rnd(2) * 0.3);
  if (t.kind === "coconut") {
    const lean = 0.3 + rnd(1) * 0.6;
    const curve = new THREE.CatmullRomCurve3([new THREE.Vector3(0, 0, 0), new THREE.Vector3(lean * 0.15, h * 0.35, 0), new THREE.Vector3(lean * 0.55, h * 0.7, 0), new THREE.Vector3(lean, h, 0)]);
    const trunk = new THREE.Mesh(new THREE.TubeGeometry(curve, 32, 0.14, 10), bark);
    grp.add(trunk);
    for (let k = 1; k < 14; k++) {  // ring scars on the trunk
      const q = curve.getPoint(k / 14);
      const ring = new THREE.Mesh(new THREE.TorusGeometry(0.15, 0.012, 4, 12), new THREE.MeshStandardMaterial({ color: "#6d5d4b" }));
      ring.position.copy(q);
      ring.rotation.x = Math.PI / 2;
      grp.add(ring);
    }
    const leaf = new THREE.MeshStandardMaterial({ color: "#3d7a2f", roughness: 0.75, side: THREE.DoubleSide });
    const top = new THREE.Vector3(lean, h, 0);
    const n = 14;
    for (let k = 0; k < n; k++) {
      const f = new THREE.Mesh(frondGeometry(3.2 + rnd(k + 9) * 0.8, 0.55 + rnd(k + 30) * 0.35), leaf);
      f.position.copy(top);
      f.rotation.y = (k / n) * Math.PI * 2 + rnd(k + 5) * 0.3;
      f.rotation.z = (rnd(k + 50) - 0.5) * 0.5;
      grp.add(f);
    }
    for (let k = 0; k < 6; k++) {
      const nut = new THREE.Mesh(new THREE.SphereGeometry(0.12, 10, 8), new THREE.MeshStandardMaterial({ color: k % 2 ? "#7a8a2e" : "#8d7a33", roughness: 0.7 }));
      nut.position.set(lean + Math.cos(k * 1.1) * 0.22, h - 0.28 - (k % 2) * 0.12, Math.sin(k * 1.1) * 0.22);
      grp.add(nut);
    }
  } else {
    const mango = t.kind === "mango";
    const trunkH = mango ? h * 0.38 : h * 0.4;
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(mango ? 0.2 : 0.1, mango ? 0.32 : 0.16, trunkH, 10), bark);
    trunk.position.y = trunkH / 2;
    grp.add(trunk);
    const crown = new THREE.MeshStandardMaterial({ color: mango ? "#2f6b2a" : "#4f8a3a", roughness: 0.9, flatShading: true });
    const crown2 = new THREE.MeshStandardMaterial({ color: mango ? "#3c7d33" : "#5d9a44", roughness: 0.9, flatShading: true });
    const branches = mango ? 4 : 5;
    for (let k = 0; k < branches; k++) {  // branches from the top of the trunk
      const a = (k / branches) * Math.PI * 2 + rnd(k) * 0.6;
      const bl = (mango ? 1.8 : 1.0) * (0.8 + rnd(k + 3) * 0.4);
      const br = new THREE.Mesh(new THREE.CylinderGeometry(mango ? 0.07 : 0.05, mango ? 0.14 : 0.08, bl, 6), bark);
      br.geometry.translate(0, bl / 2, 0);
      br.position.y = trunkH * 0.95;
      br.rotation.order = "YXZ";
      br.rotation.y = a;
      br.rotation.x = mango ? 0.75 : 0.95;
      grp.add(br);
    }
    const blobs = mango ? 11 : 7, R = mango ? 2.4 : 1.1;
    const clusters: { c: THREE.Vector3; r: number }[] = [];
    for (let k = 0; k < blobs; k++) {  // a canopy of overlapping leaf clusters
      const a = rnd(k + 40) * Math.PI * 2, d = rnd(k + 60) * R;
      const r = (mango ? 1.1 : 0.55) + rnd(k + 80) * (mango ? 0.8 : 0.35);
      const b = new THREE.Mesh(new THREE.IcosahedronGeometry(r, 1), k % 3 ? crown : crown2);
      b.position.set(Math.cos(a) * d, trunkH + (mango ? 1.4 : 0.8) + rnd(k + 90) * (mango ? 1.8 : 0.7) - d * 0.25, Math.sin(a) * d);
      b.scale.y = 0.8;
      grp.add(b);
      clusters.push({ c: b.position.clone(), r });
    }
    if (!mango) {  // frangipani flowers, set into the surface of a leaf cluster (not floating above it)
      const flower = new THREE.MeshStandardMaterial({ color: "#fdf6e3", emissive: "#3a3520", roughness: 0.6 });
      for (let k = 0; k < 18; k++) {
        const { c, r } = clusters[k % clusters.length];
        const a = rnd(k + 100) * Math.PI * 2, up = 0.2 + rnd(k + 140) * 0.7;  // upper and side faces
        const dir = new THREE.Vector3(Math.cos(a) * Math.sqrt(1 - up * up), up, Math.sin(a) * Math.sqrt(1 - up * up));
        const fl = new THREE.Mesh(new THREE.SphereGeometry(0.09, 6, 5), flower);
        // the icosahedron (detail 1) surface lies at about 0.9 r; scale.y = 0.8 flattens it
        fl.position.set(c.x + dir.x * r * 0.88, c.y + dir.y * r * 0.88 * 0.8, c.z + dir.z * r * 0.88);
        grp.add(fl);
      }
    }
  }
  grp.rotation.y = (t.rotation * Math.PI) / 180;
  grp.position.set(p[0] * MM, (t.z ?? 0) * MM, -p[1] * MM);
  grp.traverse((o) => { o.userData.kind = "tree"; if (o instanceof THREE.Mesh) { o.castShadow = true; o.receiveShadow = true; } });
  return grp;
}

/** A flat outline with a height at each point (the sloping drive, a road above or below the site). */
function surfaceMesh(ring: XY[], z: number[], mat: THREE.Material, holes: XY[][] = [], holeZ: number[][] = []): THREE.Mesh {
  const open = (r: XY[]) => r.slice(0, r.length > 2 && r[0][0] === r[r.length - 1][0] && r[0][1] === r[r.length - 1][1] ? -1 : undefined);
  const outer = open(ring);
  const faces = THREE.ShapeUtils.triangulateShape(outer.map(([x, y]) => new THREE.Vector2(x, y)), holes.map((h) => open(h).map(([x, y]) => new THREE.Vector2(x, y))));
  // the indices run over the outline and then each hole, in that order
  const pts = [...outer, ...holes.flatMap(open)];
  z = [...z.slice(0, outer.length), ...holes.flatMap((h, k) => (holeZ[k] ?? []).slice(0, open(h).length))];
  const pos: number[] = [];
  for (const f of faces) for (const i of f) pos.push(pts[i][0] * MM, (z[i] ?? 0) * MM, -pts[i][1] * MM);
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.computeVertexNormals();
  // UVs in metres so textures repeat like on the flat patches
  const uv: number[] = [];
  for (const f of faces) for (const i of f) uv.push(pts[i][0] * MM, pts[i][1] * MM);
  g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  return new THREE.Mesh(g, mat);
}

// small canvas textures so floors, grass and road do not look like flat plastic (repeat in metres)
const TEXTURES = new Map<string, THREE.Texture>();
// photographed surfaces (Poly Haven, CC0; public/textures/credits.json): metres one image covers. Loaded once, then
// blended as grey grain under the chosen colour, so colour schemes still work; the drawn pattern shows until they load.
const PHOTO: Partial<Record<TexKind, number>> = { plaster: 3, stone: 2, rooftile: 2.5, plank: 1.7, grass: 2, asphalt: 3 };
const PHOTO_IMG = new Map<TexKind, HTMLImageElement>();
if (typeof Image !== "undefined") for (const k of Object.keys(PHOTO) as TexKind[]) { const im = new Image(); im.src = `/textures/${k}.jpg`; PHOTO_IMG.set(k, im); }
type TexKind = "tile" | "plank" | "speckle" | "grass" | "asphalt" | "plaster" | "stone" | "rooftile";

function texture(kind: TexKind, base: string, size = 0.6): THREE.Texture {
  const key = `${kind}${base}${size}`;
  if (TEXTURES.has(key)) return TEXTURES.get(key)!;
  const c = document.createElement("canvas");
  c.width = c.height = PHOTO[kind] ? 512 : 128;  // room for the photo's grain; the drawn pattern is in 128 units
  const x = c.getContext("2d")!;
  x.scale(c.width / 128, c.width / 128);
  x.fillStyle = base;
  x.fillRect(0, 0, 128, 128);
  let seed = 7;
  const rand = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  if (kind === "speckle" || kind === "grass" || kind === "asphalt") {
    for (let i = 0; i < 2600; i++) {
      const v = rand();
      x.fillStyle = kind === "grass" ? `rgba(${40 + v * 40},${80 + v * 60},${30 + v * 20},0.35)` : `rgba(${v > 0.5 ? 255 : 0},${v > 0.5 ? 255 : 0},${v > 0.5 ? 255 : 0},0.10)`;
      x.fillRect(rand() * 128, rand() * 128, kind === "grass" ? 1 : 2, kind === "grass" ? 3 : 2);
    }
  }
  if (kind === "tile") { x.strokeStyle = "rgba(0,0,0,0.16)"; x.lineWidth = 2; x.strokeRect(1, 1, 126, 126); }
  if (kind === "plaster") {  // trowelled plaster: soft blotches and fine grain, no pattern you can see repeat
    for (let i = 0; i < 60; i++) {
      const v = rand(), r = 10 + rand() * 24;
      x.fillStyle = `rgba(${v > 0.5 ? 255 : 60},${v > 0.5 ? 255 : 55},${v > 0.5 ? 250 : 45},${0.006 + rand() * 0.01})`;
      x.beginPath(); x.arc(rand() * 128, rand() * 128, r, 0, Math.PI * 2); x.fill();
    }
    for (let i = 0; i < 1800; i++) { x.fillStyle = `rgba(0,0,0,${rand() * 0.025})`; x.fillRect(rand() * 128, rand() * 128, 1, 1); }
  }
  if (kind === "stone") {  // plinth of dressed stone blocks, staggered courses
    for (let row = 0; row < 4; row++) {
      for (let col = -1; col < 3; col++) {
        const bx = col * 64 + (row % 2) * 32, v = rand();
        x.fillStyle = `rgba(${v > 0.5 ? 255 : 0},${v > 0.5 ? 240 : 0},${v > 0.5 ? 220 : 0},${0.04 + rand() * 0.08})`;
        x.fillRect(bx + 2, row * 32 + 2, 60, 28);
      }
      x.fillStyle = "rgba(0,0,0,0.35)"; x.fillRect(0, row * 32, 128, 2);
      for (let col = -1; col < 3; col++) x.fillRect(col * 64 + (row % 2) * 32, row * 32, 2, 32);
    }
  }
  if (kind === "rooftile") {  // Mangalore-style clay tiles: rows with a shadow under each course
    for (let row = 0; row < 8; row++) {
      x.fillStyle = "rgba(0,0,0,0.28)"; x.fillRect(0, row * 16 + 13, 128, 3);
      x.fillStyle = "rgba(255,220,190,0.10)"; x.fillRect(0, row * 16, 128, 3);
      for (let col = 0; col < 8; col++) { x.fillStyle = `rgba(0,0,0,${0.03 + rand() * 0.07})`; x.fillRect(col * 16 + (row % 2) * 8, row * 16, 15, 13); }
    }
  }
  if (kind === "plank") {
    for (let i = 0; i < 4; i++) { x.fillStyle = `rgba(0,0,0,${0.04 + rand() * 0.06})`; x.fillRect(0, i * 32, 128, 32); x.fillStyle = "rgba(0,0,0,0.25)"; x.fillRect(0, i * 32, 128, 1.5); }
  }
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(1 / size, 1 / size);
  t.colorSpace = THREE.SRGBColorSpace;
  const img = PHOTO_IMG.get(kind), metres = PHOTO[kind];
  if (img && metres) {
    const paint = () => {
      if (!img.naturalWidth) return;  // missing file: keep the drawn pattern
      const y = c.getContext("2d")!;
      y.setTransform(1, 0, 0, 1, 0, 0);
      y.fillStyle = base;
      y.fillRect(0, 0, 512, 512);
      y.filter = "grayscale(1) contrast(1.15)";
      y.globalCompositeOperation = "overlay";
      y.globalAlpha = kind === "plaster" ? 0.45 : 1;  // a painted wall: a hint of trowel marks, not a stained one
      y.drawImage(img, 0, 0, 512, 512);
      t.repeat.set(1 / metres, 1 / metres);
      t.needsUpdate = true;
    };
    if (img.complete) paint(); else img.addEventListener("load", paint, { once: true });
  }
  TEXTURES.set(key, t);
  return t;
}

const ENVS = new WeakMap<THREE.WebGLRenderer, THREE.Texture>();
/** Soft light from all round (image-based, as architectural viewers use), so walls, roof and glass read like a photograph
 *  rather than flat plastic. One per renderer. */
function daylightEnv(renderer: THREE.WebGLRenderer): THREE.Texture {
  let t = ENVS.get(renderer);
  if (!t) {
    const pm = new THREE.PMREMGenerator(renderer);
    t = pm.fromScene(new RoomEnvironment(), 0.04).texture;
    pm.dispose();
    ENVS.set(renderer, t);
  }
  return t;
}

/** Dusk: deep blue overhead, a warm glow on the horizon, as in an architect's evening render. */
function duskSky(): THREE.Texture {
  const c = document.createElement("canvas");
  c.width = 4; c.height = 256;
  const x = c.getContext("2d")!;
  const g = x.createLinearGradient(0, 0, 0, 256);
  // the horizon of an eye-level picture is about half-way down: the warm glow sits just above it
  g.addColorStop(0, "#14203d"); g.addColorStop(0.2, "#2a4473"); g.addColorStop(0.36, "#6c7ca6"); g.addColorStop(0.46, "#d49d84"); g.addColorStop(0.54, "#f0bd8e"); g.addColorStop(1, "#f6d2a2");
  x.fillStyle = g;
  x.fillRect(0, 0, 4, 256);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/** Texture coordinates in metres on a box, so photo textures keep their real size on any panel. */
function metresUV(geo: THREE.BufferGeometry) {
  const p = geo.attributes.position, n = geo.attributes.normal, uv = geo.attributes.uv;
  for (let k = 0; k < p.count; k++) {
    const [x, y, z, nx, ny] = [p.getX(k), p.getY(k), p.getZ(k), Math.abs(n.getX(k)), Math.abs(n.getY(k))];
    if (ny > 0.5) uv.setXY(k, x, z); else if (nx > 0.5) uv.setXY(k, z, y); else uv.setXY(k, x, y);
  }
  uv.needsUpdate = true;
}

function skyTexture(vivid = false): THREE.Texture {
  const c = document.createElement("canvas");
  c.width = vivid ? 512 : 4; c.height = 256;
  const x = c.getContext("2d")!;
  const g = x.createLinearGradient(0, 0, 0, 256);
  if (vivid) { g.addColorStop(0, "#8fb5da"); g.addColorStop(0.5, "#c4daee"); g.addColorStop(1, "#edf2f5"); }  // the pictures: a calm, hazy sky
  else { g.addColorStop(0, "#8fb6dc"); g.addColorStop(0.6, "#cfe0ee"); g.addColorStop(1, "#eef3f2"); }
  x.fillStyle = g;
  x.fillRect(0, 0, c.width, 256);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/** The pictures' surroundings: shrubs along the compound wall and round the house (clear of the gate, the
 *  drive, the path and the doors), in muted greens, so the house is not standing on bare grass. */
function landscape(geo: HouseGeometry, evening: boolean): THREE.Group {
  const out = new THREE.Group();
  let seed = 29;
  const rand = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const greens = evening ? ["#22361f", "#2a4226", "#1d3020"] : ["#55704a", "#4a6541", "#61795a", "#506b47"];
  const blooms = ["#e0457b", "#f26b3a", "#f5c542", "#ffffff", "#c2185b"];
  const mat = (c: string) => new THREE.MeshStandardMaterial({ color: c, roughness: 0.95 });
  const leafMats = greens.map(mat), bloomMats = blooms.map(mat);
  const inside = (p: XY, ring: XY[]) => {
    let c = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j];
      if ((yi > p[1]) !== (yj > p[1]) && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) c = !c;
    }
    return c;
  };
  const drives = geo.patches.filter((q) => q.kind === "drive" || q.kind === "road").map((q) => q.ring);
  const plinths = geo.extrusions.filter((e) => e.kind === "plinth").map((e) => e.rings[0]);
  const keepClear = geo.boxes.filter((b) => b.kind === "gate" || b.kind === "step" || b.kind === "main-door" || b.kind === "door")
    .map((b) => [(b.a[0] + b.b[0]) / 2, (b.a[1] + b.b[1]) / 2] as XY);
  const walls = geo.boxes.filter((b) => b.kind === "compound");
  const toWall = (p: XY) => Math.min(Infinity, ...walls.map((w) => {  // distance from a compound wall's centre line
    const dx = w.b[0] - w.a[0], dy = w.b[1] - w.a[1], L2 = dx * dx + dy * dy || 1;
    const t = Math.max(0, Math.min(1, ((p[0] - w.a[0]) * dx + (p[1] - w.a[1]) * dy) / L2));
    return Math.hypot(p[0] - (w.a[0] + t * dx), p[1] - (w.a[1] + t * dy));
  }));
  const free = (p: XY) => !drives.some((r) => inside(p, r)) && !plinths.some((r) => inside(p, r))
    && keepClear.every((q) => Math.hypot(q[0] - p[0], q[1] - p[1]) > 1500) && toWall(p) > 750;  // never into the compound wall
  const shrub = (p: XY) => {
    const b = new THREE.Group();
    const size = 0.28 + rand() * 0.22, flowering = false;  // bright flower dots read as a cartoon
    for (let k = 0; k < 4; k++) {
      const r = size * (0.7 + rand() * 0.5);
      const m = new THREE.Mesh(new THREE.IcosahedronGeometry(r, 2), leafMats[Math.floor(rand() * leafMats.length)]);
      m.position.set((rand() - 0.5) * size * 1.1, r * 0.9 + rand() * size * 0.5, (rand() - 0.5) * size * 1.1);
      m.castShadow = true;
      b.add(m);
    }
    if (flowering) {
      const bm = bloomMats[Math.floor(rand() * bloomMats.length)];
      for (let k = 0; k < 7; k++) {
        const f = new THREE.Mesh(new THREE.SphereGeometry(0.05, 6, 5), bm);
        f.position.set((rand() - 0.5) * size * 2, size * (1.1 + rand() * 0.8), (rand() - 0.5) * size * 2);
        b.add(f);
      }
    }
    b.position.set(p[0] * MM, 0, -p[1] * MM);
    b.userData.kind = "tree";  // so it is left out when it would stand between the camera and the house
    out.add(b);
  };
  // along the inside of the compound wall
  const yard = geo.patches.find((q) => q.kind === "yard")?.ring;
  const mid: XY = yard ? [yard.reduce((a, q) => a + q[0], 0) / yard.length, yard.reduce((a, q) => a + q[1], 0) / yard.length] : [0, 0];
  for (const w of geo.boxes.filter((b) => b.kind === "compound" && Math.hypot(b.b[0] - b.a[0], b.b[1] - b.a[1]) > 1200)) {
    const L = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]), d: XY = [(w.b[0] - w.a[0]) / L, (w.b[1] - w.a[1]) / L];
    let nrm: XY = [-d[1], d[0]];
    const m: XY = [(w.a[0] + w.b[0]) / 2, (w.a[1] + w.b[1]) / 2];
    if ((mid[0] - m[0]) * nrm[0] + (mid[1] - m[1]) * nrm[1] < 0) nrm = [-nrm[0], -nrm[1]];
    for (let t = 600; t < L - 600; t += 1100 + rand() * 500) {
      const p: XY = [w.a[0] + d[0] * t + nrm[0] * 1000, w.a[1] + d[1] * t + nrm[1] * 1000];  // clear of the wall
      if (free(p)) shrub(p);
    }
  }
  // round the house, just off the plinth
  for (const ring of plinths.slice(0, 1)) {
    for (let i = 0; i + 1 < ring.length; i++) {
      const a = ring[i], b = ring[i + 1], L = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (L < 1500) continue;
      const d: XY = [(b[0] - a[0]) / L, (b[1] - a[1]) / L];
      for (const side of [1, -1]) {
        const nrm: XY = [-d[1] * side, d[0] * side];
        const probe: XY = [a[0] + d[0] * L / 2 + nrm[0] * 600, a[1] + d[1] * L / 2 + nrm[1] * 600];
        if (inside(probe, ring)) continue;  // the outward side only
        for (let t = 700; t < L - 700; t += 1400 + rand() * 600) {
          const p: XY = [a[0] + d[0] * t + nrm[0] * 650, a[1] + d[1] * t + nrm[1] * 650];
          if (free(p) && (!yard || inside(p, yard))) shrub(p);
        }
      }
    }
  }
  return out;
}

/** A model scaled into its anchor box: width along a-b, depth = thickness, front turned to `face`. */
function placeModel(b: HouseGeometry["boxes"][number], proto: THREE.Object3D): THREE.Object3D {
  const inner = proto.clone(true);
  const bb = new THREE.Box3().setFromObject(inner);
  const size = bb.getSize(new THREE.Vector3()), centre = bb.getCenter(new THREE.Vector3());
  const len = Math.hypot(b.b[0] - b.a[0], b.b[1] - b.a[1]) * MM;
  const sx = len / Math.max(size.x, 1e-6), sy = ((b.z1 - b.z0) * MM) / Math.max(size.y, 1e-6), sz = (b.thickness * MM) / Math.max(size.z, 1e-6);
  inner.scale.set(sx, sy, sz);
  inner.position.set(-centre.x * sx, -bb.min.y * sy, -centre.z * sz);
  const outer = new THREE.Group();
  outer.add(inner);
  outer.position.set(((b.a[0] + b.b[0]) / 2) * MM, b.z0 * MM, (-(b.a[1] + b.b[1]) / 2) * MM);
  const f = b.face ?? [0, 1];
  outer.rotation.y = Math.atan2(f[0], -f[1]);  // model front (+z) to the plan direction (x, y) -> world (x, -y)
  outer.traverse((o) => { o.userData.kind = b.kind; if (o instanceof THREE.Mesh) { o.castShadow = true; o.receiveShadow = true; } });
  return outer;
}

const MM = 0.001; // three.js units are metres
// what stops you when walking inside
const WALKABLE = new Set(["finish", "slab", "plinth", "step", "landing", "roof-slab", "drive", "yard", "road"]);
const DOWN = new THREE.Vector3(0, -1, 0);
const floorRay = new THREE.Raycaster();
const BLOCKING = new Set(["wall", "sill-wall", "glass", "door", "main-door", "frame", "pillar", "compound", "gate", "parapet", "furniture", "car"]);

export function shapeFrom(rings: XY[][]): THREE.Shape {
  // plan (x, y) -> shape (x, y); the mesh is later rotated so plan y becomes -z
  const toV = (r: XY[]) => r.map(([x, y]) => new THREE.Vector2(x * MM, y * MM));
  const outer = toV(rings[0]);
  const shape = new THREE.Shape(outer);
  // each hole runs the other way round: three.js only turns holes when it turns a counter-clockwise outline, so a
  // parapet's inner ring (same way round as a clockwise footprint) got its faces pointing into the wall, and was unseen
  const cw = THREE.ShapeUtils.isClockWise(outer);
  for (const hole of rings.slice(1)) { const h = toV(hole); shape.holes.push(new THREE.Path(THREE.ShapeUtils.isClockWise(h) === cw ? h.reverse() : h)); }
  return shape;
}

function boxMesh(a: XY, b: XY, thickness: number, z0: number, z1: number, mat: THREE.Material): THREE.Mesh {
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]) * MM;
  const geo = new THREE.BoxGeometry(Math.max(len, 0.001), Math.max((z1 - z0) * MM, 0.001), Math.max(thickness * MM, 0.005));
  const m = new THREE.Mesh(geo, mat);
  m.position.set(((a[0] + b[0]) / 2) * MM, ((z0 + z1) / 2) * MM, (-(a[1] + b[1]) / 2) * MM);
  m.rotation.y = Math.atan2(b[1] - a[1], b[0] - a[0]);
  return m;
}

const FINISH_COLOUR: Record<FinishKind, string> = {
  tile: "#ece8e1", "wet-tile": "#d3d9dd", wood: "#c09a72", "red-oxide": "#9b3b2b", granite: "#7a7673", concrete: "#aaa69f",
};

function labelSprite(text: string): THREE.Sprite {
  const c = document.createElement("canvas");
  const ctx2 = c.getContext("2d");
  c.width = 512; c.height = 96;
  if (ctx2) {
    ctx2.fillStyle = "rgba(255,255,255,0.85)";
    ctx2.fillRect(0, 12, 512, 72);
    ctx2.fillStyle = "#1f2933";
    ctx2.font = "600 44px Inter, Arial, sans-serif";
    ctx2.textAlign = "center";
    ctx2.textBaseline = "middle";
    ctx2.fillText(text.toUpperCase(), 256, 50, 490);
  }
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false }));
  s.scale.set(2.4, 0.45, 1);
  s.renderOrder = 10;
  return s;
}

function serviceMesh(s: HouseGeometry["services"][number]): THREE.Object3D {
  const grp = new THREE.Group();
  const x = s.center[0] * MM, z = -s.center[1] * MM;
  const concrete = new THREE.MeshStandardMaterial({ color: "#bdb7ad", roughness: 0.95 });
  if (s.kind === "swimming_pool") {  // water just below the ground, a stone coping all round
    const w = s.size_x * MM, d = s.size_y * MM, rim = 0.3;
    const stone = new THREE.MeshStandardMaterial({ color: "#d9d3c7", roughness: 0.8 });
    for (const [dx, dz, sx, sz] of [[0, -(d + rim) / 2, w + 2 * rim, rim], [0, (d + rim) / 2, w + 2 * rim, rim], [-(w + rim) / 2, 0, rim, d], [(w + rim) / 2, 0, rim, d]]) {
      const c = new THREE.Mesh(new THREE.BoxGeometry(sx, 0.08, sz), stone);
      c.position.set(x + dx, 0.04, z + dz);
      grp.add(c);
    }
    const water = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshStandardMaterial({ color: "#4fb3d9", roughness: 0.1, metalness: 0.1, transparent: true, opacity: 0.9 }));
    water.rotation.x = -Math.PI / 2;
    water.position.set(x, 0.02, z);
    grp.add(water);
  } else if (s.kind === "well") {  // round well with a 0.9 m parapet and dark water inside
    const r = (s.size_x / 2) * MM;
    const ring = new THREE.Mesh(new THREE.CylinderGeometry(r, r, 0.9, 32, 1, true), new THREE.MeshStandardMaterial({ color: "#d8d2c6", roughness: 0.9, side: THREE.DoubleSide }));
    ring.position.set(x, 0.45, z);
    const water = new THREE.Mesh(new THREE.CircleGeometry(r * 0.85, 32), new THREE.MeshStandardMaterial({ color: "#2c4a5a", roughness: 0.2 }));
    water.rotation.x = -Math.PI / 2;
    water.position.set(x, 0.2, z);
    grp.add(ring, water);
  } else if (s.round) {  // soak pit cover
    const r = (s.size_x / 2) * MM;
    const lid = new THREE.Mesh(new THREE.CylinderGeometry(r, r, 0.12, 24), concrete);
    lid.position.set(x, 0.06, z);
    grp.add(lid);
  } else {  // septic tank cover slab, rainwater pit grating
    const lid = new THREE.Mesh(new THREE.BoxGeometry(s.size_x * MM, 0.15, s.size_y * MM),
      s.kind === "rainwater_pit" ? new THREE.MeshStandardMaterial({ color: "#5d6a63", roughness: 0.6, metalness: 0.3 }) : concrete);
    lid.position.set(x, 0.075, z);
    grp.add(lid);
  }
  grp.userData.kind = s.kind;
  grp.traverse((o) => { if (o instanceof THREE.Mesh) { o.castShadow = true; o.receiveShadow = true; } });
  return grp;
}

/** Steel gate: two rails and vertical bars, so the yard is visible through it. */
function gateMesh(b: HouseGeometry["boxes"][number], mat: THREE.Material): THREE.Group {
  const grp = new THREE.Group();
  const len = Math.hypot(b.b[0] - b.a[0], b.b[1] - b.a[1]);
  const d: XY = [(b.b[0] - b.a[0]) / len, (b.b[1] - b.a[1]) / len];
  const at = (s: number): XY => [b.a[0] + d[0] * s, b.a[1] + d[1] * s];
  const parts = [boxMesh(b.a, b.b, 50, b.z0 + 100, b.z0 + 160, mat), boxMesh(b.a, b.b, 50, b.z1 - 60, b.z1, mat)];
  for (let s = 0; s <= len; s += 130) parts.push(boxMesh(at(Math.max(0, s - 12)), at(Math.min(len, s + 12)), 25, b.z0 + 60, b.z1, mat));
  for (const p of parts) { p.userData.kind = "gate"; p.castShadow = true; grp.add(p); }
  return grp;
}

export function buildScene(geo: HouseGeometry, look: Look, opts: { roof: boolean; maxFloor: number; names?: boolean; hide?: Set<string>; evening?: boolean;
  style?: Style3D; models?: Map<string, THREE.Object3D> | null }): THREE.Group {
  const g = new THREE.Group();
  const zones = opts.style === "zones";
  const topFloor = Math.max(0, ...geo.extrusions.map((e) => e.floor));
  // tag what floor an object belongs to (roof parts sit above the top floor) so the exploded view can lift it
  const tag = (o: THREE.Object3D, floor: number, roofPart = false) => { o.userData.floor = roofPart ? topFloor + 1 : floor; return o; };
  const zoneMats = new Map<string, THREE.Material>();
  const zoneMat = (c: string) => {
    if (!zoneMats.has(c)) zoneMats.set(c, new THREE.MeshStandardMaterial({ color: c, roughness: 0.7, transparent: true, opacity: 0.88 }));
    return zoneMats.get(c)!;
  };
  const mats = {
    wall: new THREE.MeshStandardMaterial({ map: texture("plaster", look.wall, 1.6), roughness: 0.9 }),
    plinth: new THREE.MeshStandardMaterial({ map: texture("stone", "#8d8478", 0.9), roughness: 1 }),
    slab: new THREE.MeshStandardMaterial({ color: look.floor, roughness: 0.95 }),
    roof: new THREE.MeshStandardMaterial({ map: texture("rooftile", look.roof, 0.5), roughness: 0.75, side: THREE.DoubleSide }),
    // at dusk the windows glow with the light of the rooms behind them
    glass: opts.evening ? new THREE.MeshStandardMaterial({ color: "#ffd9a0", emissive: "#ffb35c", emissiveIntensity: 1.3, transparent: true, opacity: 0.92, roughness: 0.2 })
      : new THREE.MeshStandardMaterial({ color: look.glass ?? "#7fb3d5", transparent: true, opacity: look.glass ? 0.82 : 0.45, roughness: 0.08, metalness: look.glass ? 0.5 : 0 }),
    cladStone: new THREE.MeshStandardMaterial({ map: texture("stone", "#8e8b86", 0.6), roughness: 0.95 }),
    cladWood: new THREE.MeshStandardMaterial({ map: texture("plank", "#7b4a2a", 0.9), roughness: 0.6 }),
    door: new THREE.MeshStandardMaterial({ color: "#7a5230", roughness: 0.7 }),
    step: new THREE.MeshStandardMaterial({ color: "#b7aea0", roughness: 0.9 }),
    mainDoor: new THREE.MeshStandardMaterial({ color: "#4e2f17", roughness: 0.5 }),
    frame: new THREE.MeshStandardMaterial({ color: "#5b3a22", roughness: 0.6 }),
    concrete: new THREE.MeshStandardMaterial({ map: texture("speckle", "#d9d4ca", 0.8), roughness: 0.9 }),
    // flat roofs and terraces: a tiled deck darker than the white parapets, and a grey coping on the parapet tops, so the
    // parapet's inner face does not melt into the floor next to it
    deck: new THREE.MeshStandardMaterial({ map: texture("tile", look.roof === DEFAULT_LOOK.roof ? "#aba499" : look.roof, 0.6), roughness: 0.85,
      polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -4 }),  // drawn over the slab top just below it, even from far away
    coping: new THREE.MeshStandardMaterial({ map: texture("speckle", "#9f998f", 0.6), roughness: 0.9 }),
    compound: new THREE.MeshStandardMaterial({ map: texture("plaster", "#d6cdbf", 1.6), roughness: 1 }),
    gate: new THREE.MeshStandardMaterial({ color: "#2f3438", roughness: 0.4, metalness: 0.6 }),
    road: new THREE.MeshStandardMaterial({ map: texture("asphalt", "#4a4d50", 2), roughness: 1, side: THREE.DoubleSide }),
    drive: new THREE.MeshStandardMaterial({ map: texture("tile", "#a59d92", 0.4), roughness: 0.9, side: THREE.DoubleSide }),
    mark: new THREE.MeshStandardMaterial({ color: "#f2f2ee", roughness: 0.6, side: THREE.DoubleSide }),  // road centre line
    yard: new THREE.MeshStandardMaterial({ map: texture("grass", "#93ad74", 1.5), roughness: 1 }),
  };
  const finishMats = new Map<FinishKind, THREE.Material>();
  const finishMat = (f: FinishKind) => {
    if (!finishMats.has(f)) {
      const map = f === "tile" || f === "wet-tile" ? texture("tile", FINISH_COLOUR[f], f === "tile" ? 0.6 : 0.3) : f === "wood" ? texture("plank", FINISH_COLOUR[f], 0.8)
        : texture("speckle", FINISH_COLOUR[f], 0.5);
      finishMats.set(f, new THREE.MeshStandardMaterial({ map, roughness: f === "granite" || f === "tile" ? 0.35 : 0.8 }));
    }
    return finishMats.get(f)!;
  };
  for (const p of geo.patches) {
    const mat = p.kind === "road" ? mats.road : p.kind === "drive" ? mats.drive : p.kind === "mark" ? mats.mark : mats.yard;
    const lift = p.kind === "road" ? 4 : p.kind === "drive" || p.kind === "mark" ? 8 : 2;  // mm, so the surfaces do not flicker into each other
    let mesh: THREE.Mesh;
    if (p.z) mesh = surfaceMesh(p.ring, p.z.map((v) => v + lift), mat, p.holes, p.holeZ?.map((h) => h.map((v) => v + lift)));
    else {
      mesh = new THREE.Mesh(new THREE.ShapeGeometry(shapeFrom([p.ring])), mat);
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.y = lift * MM;
    }
    mesh.receiveShadow = true;
    mesh.userData.kind = p.kind;
    g.add(mesh);
  }
  for (const e of geo.extrusions) {
    if (e.floor > opts.maxFloor) continue;
    if (!opts.roof && (e.kind === "roof-slab" || e.kind === "parapet")) continue;
    if (zones && e.kind === "wall") continue;
    if (zones && e.kind === "finish") {  // concept diagram: each room as a coloured block by who uses it
      const z = ZONE[e.room ?? "other"] ?? ZONE.other;
      const block = new THREE.Mesh(new THREE.ExtrudeGeometry(shapeFrom(e.rings), { depth: 2.4, bevelEnabled: false }), zoneMat(z.colour));
      block.rotation.x = -Math.PI / 2;
      block.position.y = e.z0 * MM;
      block.castShadow = block.receiveShadow = true;
      block.userData.kind = "zone";
      g.add(tag(block, e.floor));
      continue;
    }
    const ext = new THREE.ExtrudeGeometry(shapeFrom(e.rings), { depth: (e.z1 - e.z0) * MM, bevelEnabled: false });
    // an extrusion's group 0 is its top and bottom, group 1 its sides: the parapet gets a coping on top
    const mat = e.kind === "finish" ? finishMat(e.finish ?? "tile") : e.kind === "parapet" ? [mats.coping, mats.wall] : e.kind === "wall" ? mats.wall
      : e.kind === "plinth" ? mats.plinth : e.kind === "roof-slab" ? mats.concrete : mats.slab;
    const mesh = new THREE.Mesh(ext, mat);
    if (e.kind === "roof-slab") {  // the walkable deck on top; the slab's edge and underside stay concrete
      const deck = new THREE.Mesh(new THREE.ShapeGeometry(shapeFrom(e.rings)), mats.deck);
      deck.rotation.x = -Math.PI / 2;
      deck.position.y = e.z1 * MM + 0.004;
      deck.receiveShadow = true;
      deck.userData.kind = "roof-slab";
      g.add(tag(deck, e.floor, true));
    }
    mesh.rotation.x = -Math.PI / 2;
    mesh.position.y = e.z0 * MM;
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.userData.kind = e.kind;
    g.add(tag(mesh, e.floor, e.kind === "roof-slab" || e.kind === "parapet"));
  }
  const colourMats = new Map<string, THREE.Material>();
  const colourMat = (c: string, glow: boolean) => {
    const k = `${c}${glow}`;
    if (!colourMats.has(k)) colourMats.set(k, new THREE.MeshStandardMaterial({ color: c, roughness: 0.6, emissive: glow ? c : "#000000", emissiveIntensity: glow ? 1.4 : 0 }));
    return colourMats.get(k)!;
  };
  const lastFloor = Math.max(0, ...geo.boxes.map((x) => x.floor));
  const topShown = Math.min(opts.maxFloor, lastFloor);
  const ceilingShown = opts.roof && opts.maxFloor >= lastFloor;  // the top floor shown has its roof / the slab above
  let wallLights = 0;
  for (const b of geo.boxes) {
    if (b.floor > opts.maxFloor) continue;
    const grp = GROUP_OF[b.kind];
    if (grp && opts.hide?.has(grp)) continue;
    if ((b.kind === "tank" || b.roofPart) && !opts.roof) continue;
    // fans and ceiling lights hang from the ceiling: without it they would float in the air
    if ((b.kind === "fan" || b.kind === "light") && !b.wallLight && b.floor === topShown && !ceilingShown) continue;
    if (zones && b.kind !== "compound" && b.kind !== "gate" && b.kind !== "step") continue;
    if (b.kind === "cladding") {
      if (!look.cladding) continue;
      const m = boxMesh(b.a, b.b, b.thickness, b.z0, b.z1, b.clad === "wood" ? mats.cladWood : mats.cladStone);
      metresUV(m.geometry);
      m.castShadow = m.receiveShadow = true;
      m.userData.kind = "cladding";
      g.add(tag(m, b.floor));
      // at dusk: a wall light washing each full-height panel, as on the evening renders of new Kerala houses
      if (opts.evening && b.z1 - b.z0 > 2000 && Math.hypot(b.b[0] - b.a[0], b.b[1] - b.a[1]) > 900 && wallLights < 6) {
        wallLights++;
        const mid = new THREE.Vector3(((b.a[0] + b.b[0]) / 2) * MM, (b.z0 + (b.z1 - b.z0) * 0.62) * MM, (-(b.a[1] + b.b[1]) / 2) * MM);
        const out = new THREE.Vector3(b.face?.[0] ?? 0, 0, -(b.face?.[1] ?? 1));  // the wall's outward side
        const lampPos = mid.clone().addScaledVector(out, 0.08);
        const fixture = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.18, 0.08), new THREE.MeshStandardMaterial({ color: "#2b2b2b", emissive: "#ffcf8a", emissiveIntensity: 0.6 }));
        fixture.position.copy(lampPos);
        g.add(tag(fixture, b.floor));
        for (const dir of [-1, 1]) {  // up and down light cones on the wall
          const spot = new THREE.SpotLight("#ffc88a", 9, 3.2, 0.42, 0.75, 1.4);
          spot.position.copy(lampPos.clone().addScaledVector(out, 0.05));
          spot.target.position.copy(lampPos.clone().add(new THREE.Vector3(0, dir * 1.5, 0)).addScaledVector(out, -0.12));
          g.add(tag(spot, b.floor), spot.target);
        }
      }
      continue;
    }
    if (b.kind === "car" && !b.part) {  // the car model (public/models/car.glb) when it is there, else the car drawn in code
      const proto = opts.models?.get("car");
      g.add(tag(proto ? placeModel(b, proto) : carMesh(b), b.floor));
      continue;
    }
    if (b.kind === "car" && b.part) continue;  // the car is drawn in code, no stand-in needed
    if (b.model) {  // furniture model; invisible until the models have loaded
      const proto = opts.models?.get(b.model);
      if (proto) g.add(tag(placeModel(b, proto), b.floor));
      continue;
    }
    if (b.part && opts.models) continue;
    if (b.kind === "gate") { g.add(gateMesh(b, mats.gate)); continue; }
    if (b.kind === "rail") {  // a straight bar between two 3D points (sloping handrail or a vertical post)
      const p0 = new THREE.Vector3(b.a[0] * MM, b.z0 * MM, -b.a[1] * MM), p1 = new THREE.Vector3(b.b[0] * MM, b.z1 * MM, -b.b[1] * MM);
      const len = p0.distanceTo(p1);
      if (len < 1e-3) continue;
      const m = new THREE.Mesh(new THREE.CylinderGeometry(b.thickness * MM / 2, b.thickness * MM / 2, len, 8), colourMat(b.color ?? "#3a3f44", false));
      m.position.copy(p0.clone().add(p1).multiplyScalar(0.5));
      m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), p1.clone().sub(p0).normalize());
      m.userData.kind = "rail";
      m.castShadow = true;
      g.add(tag(m, b.floor));
      continue;
    }
    if (b.color) {
      const mat = colourMat(b.color, b.kind === "light" && !!opts.evening);
      const m = b.round ? new THREE.Mesh(new THREE.CylinderGeometry(b.thickness * MM / 2, b.thickness * MM / 2, (b.z1 - b.z0) * MM, 20), mat)
        : boxMesh(b.a, b.b, b.thickness, b.z0, b.z1, mat);
      if (b.round) m.position.set(((b.a[0] + b.b[0]) / 2) * MM, ((b.z0 + b.z1) / 2) * MM, (-(b.a[1] + b.b[1]) / 2) * MM);
      m.userData.kind = b.kind;
      m.castShadow = b.kind !== "light";
      m.receiveShadow = true;
      g.add(tag(m, b.floor, b.kind === "tank"));
      if (b.kind === "light" && opts.evening && !b.wallLight) {  // wall lights only glow: a lamp each would slow the view
        const lamp = new THREE.PointLight("#ffe2b0", 2.2, 7, 1.5);
        lamp.position.set(m.position.x, m.position.y - 0.3, m.position.z);
        g.add(tag(lamp, b.floor));
      }
      continue;
    }
    const mat = b.kind === "glass" ? mats.glass : b.kind === "door" ? mats.door : b.kind === "main-door" ? mats.mainDoor
      : b.kind === "frame" ? mats.frame : b.kind === "step" || b.kind === "landing" ? mats.step : b.kind === "chajja" ? mats.concrete
      : b.kind === "compound" ? mats.compound : b.kind === "retaining" ? mats.plinth : mats.wall;
    const m = boxMesh(b.a, b.b, b.thickness, b.z0, b.z1, mat);
    m.userData.kind = b.kind;
    m.castShadow = b.kind !== "glass";
    m.receiveShadow = true;
    g.add(tag(m, b.floor));
  }
  for (const s of geo.services) g.add(serviceMesh(s));
  if (!zones && !opts.hide?.has("trees")) for (const t of geo.trees ?? []) g.add(treeMesh(t));
  if (opts.roof) for (const e of geo.extra ?? []) {  // stair cabin over the staircase on a flat roof
    if (e.floor > opts.maxFloor) continue;
    const mesh = new THREE.Mesh(new THREE.ExtrudeGeometry(shapeFrom(e.rings), { depth: (e.z1 - e.z0) * MM, bevelEnabled: false }), e.kind === "wall" ? mats.wall : mats.concrete);
    mesh.rotation.x = -Math.PI / 2;
    mesh.position.y = e.z0 * MM;
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.userData.kind = "stair-cabin";
    g.add(tag(mesh, e.floor, true));
  }
  if (opts.names || zones) {  // room names, only when asked for (they clutter the outside view)
    const top = Math.min(opts.maxFloor, Math.max(...geo.labels.map((l) => l.floor), 0));
    for (const l of geo.labels) {
      if (l.floor > opts.maxFloor || (l.floor !== top && opts.style !== "exploded")) continue;
      const s = labelSprite(l.text);
      s.position.set(l.at[0] * MM, l.z * MM + (zones ? 2.7 : 0.3), -l.at[1] * MM);
      s.userData.kind = "label";
      g.add(tag(s, l.floor));
    }
  }
  if (opts.roof && geo.roof.length) {
    const pos: number[] = [];
    const uv: number[] = [];
    for (const t of geo.roof.filter((q) => q.kind === "roof")) {
      const v = t.pts.map(([x, y, z]) => new THREE.Vector3(x * MM, z * MM, -y * MM));
      for (const p of v) pos.push(p.x, p.y, p.z);
      // texture in metres: u along the eaves, v up the slope, so tile courses run level on every roof face
      const n = new THREE.Vector3().subVectors(v[1], v[0]).cross(new THREE.Vector3().subVectors(v[2], v[0])).normalize();
      const along = new THREE.Vector3(0, 1, 0).cross(n);
      if (along.lengthSq() < 1e-6) along.set(1, 0, 0);
      along.normalize();
      const up = new THREE.Vector3().crossVectors(n, along).normalize();
      for (const p of v) uv.push(p.dot(along), p.dot(up));
    }
    const bg = new THREE.BufferGeometry();
    bg.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    bg.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
    bg.computeVertexNormals();
    const roofMesh = new THREE.Mesh(bg, mats.roof);
    roofMesh.userData.kind = "roof";
    roofMesh.castShadow = true;
    g.add(tag(roofMesh, topFloor, true));
    const gables = geo.roof.filter((q) => q.kind === "gable");
    if (gables.length) {  // gable end walls, in the wall's own plaster
      const gp = gables.flatMap((t) => t.pts.flatMap(([x, y, z]) => [x * MM, z * MM, -y * MM]));
      const gg = new THREE.BufferGeometry();
      gg.setAttribute("position", new THREE.Float32BufferAttribute(gp, 3));
      // plaster in metres: across the wall (x or z, whichever varies) and up it
      gg.setAttribute("uv", new THREE.Float32BufferAttribute(gp.flatMap((_, i) => (i % 3 === 0 ? [gp[i] + gp[i + 2], gp[i + 1]] : [])), 2));
      gg.computeVertexNormals();
      const gm = new THREE.Mesh(gg, Object.assign(mats.wall.clone(), { side: THREE.DoubleSide }));
      gm.userData.kind = "wall";
      gm.castShadow = gm.receiveShadow = true;
      g.add(tag(gm, topFloor, true));
    }
  }
  if (opts.style === "exploded") for (const o of g.children) o.position.y += (o.userData.floor ?? 0) * EXPLODE;
  if (look.model && !zones) whiteModel(g);
  return g;
}

// side = right side as seen from the road; corner = the front-left corner; rear = a back corner
export type Still = "hero" | "corner" | "rear" | "front" | "back" | "side" | "left" | "top" | "cutaway" | "evening"
  | "line-front" | "line-back" | "line-side" | "line-left";
// line drawings show the house alone: no garden, road, compound wall, trees or site services
const LINE_SKIP = new Set(["road", "drive", "mark", "yard", "compound", "gate", "retaining", "tree", "label", "zone", "light", "fan"]);

/** A drafted-looking elevation: white faces, black edges and glass, grey roof, seen straight on without perspective. */
function lineElevation(renderer: THREE.WebGLRenderer, group: THREE.Group, dir: [number, number], size: [number, number]): string {
  for (const o of [...group.children]) if (!o.userData.kind || LINE_SKIP.has(o.userData.kind)) group.remove(o);
  const off = { polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1, toneMapped: false };
  const paper = new THREE.MeshBasicMaterial({ color: "#ffffff", ...off });
  const ink = new THREE.MeshBasicMaterial({ color: "#1f1d1b", ...off });
  const tone = new THREE.MeshBasicMaterial({ color: "#c9c4bc", ...off });
  const edge = new THREE.LineBasicMaterial({ color: "#1f1d1b", toneMapped: false });
  const meshes: THREE.Mesh[] = [];
  group.traverse((o) => { if (o instanceof THREE.Mesh) meshes.push(o); });
  for (const m of meshes) {
    const k = m.userData.kind as string;
    if (LINE_SKIP.has(k)) { m.parent?.remove(m); continue; }
    m.material = k === "glass" || k === "rail" ? ink : k === "roof" || k === "chajja" || k === "tank" ? tone : paper;
    if (k !== "roof-slab" || m.geometry.type !== "ShapeGeometry") m.add(new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry, 30), edge));
  }
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#ffffff");
  scene.add(group);
  const box = new THREE.Box3().setFromObject(group), c = box.getCenter(new THREE.Vector3()), sz = box.getSize(new THREE.Vector3());
  const alongX = Math.abs(dir[0]) > 0.5, across = alongX ? sz.z : sz.x, deep = alongX ? sz.x : sz.z, top = box.max.y;
  // the ground line, in front of the house and a little wider
  const ground = new THREE.Mesh(alongX ? new THREE.BoxGeometry(0.01, 0.06, across * 1.16) : new THREE.BoxGeometry(across * 1.16, 0.06, 0.01), ink);
  ground.position.set(c.x + dir[0] * (deep / 2 + 0.5), 0, c.z + dir[1] * (deep / 2 + 0.5));
  scene.add(ground);
  const aspect = size[0] / size[1];
  let hh = top * 0.6, hw = hh * aspect;
  if (hw < across * 0.6) { hw = across * 0.6; hh = hw / aspect; }
  const cam = new THREE.OrthographicCamera(-hw, hw, hh, -hh, 0.1, 2000);
  cam.position.set(c.x + dir[0] * (deep + 60), top / 2, c.z + dir[1] * (deep + 60));
  cam.lookAt(c.x, top / 2, c.z);
  renderer.shadowMap.enabled = false;
  renderer.render(scene, cam);
  renderer.shadowMap.enabled = true;
  const url = renderer.domElement.toDataURL("image/png");
  group.traverse((o) => { if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments) o.geometry.dispose(); });
  return url;
}

/** Still images of the house for presentations, rendered off screen at print size (PNG data URLs). */
export async function renderStills(model: Model, derived: Derived, look: Look, kinds: Still[], size: [number, number] = [1600, 1000]): Promise<Record<string, string>> {
  const geo = buildHouse(model, derived);
  const names = [...new Set(geo.boxes.flatMap((b) => (b.model ? [b.model] : [])))];
  const models = await loadModels(names).catch(() => null);
  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setSize(size[0], size[1], false);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.NeutralToneMapping;  // true material colours with normal contrast (Khronos PBR Neutral)
  renderer.toneMappingExposure = 1.0;
  const env = daylightEnv(renderer);
  const [x0, y0, x1, y1] = geo.bounds;
  const cx = ((x0 + x1) / 2) * MM, cz = (-(y0 + y1) / 2) * MM, span = Math.max(x1 - x0, y1 - y0) * MM, h = geo.height * MM;
  const road = ({ S: [0, 1], N: [0, -1], E: [1, 0], W: [-1, 0] } as Record<string, [number, number]>)[model.plot.road_side ?? "S"] ?? [0, 1];
  const out: Record<string, string> = {};
  try {
    for (const kind of kinds) {
      if (kind.startsWith("line-")) {
        const side: [number, number] = [-road[1], road[0]];
        const dir: [number, number] = kind === "line-front" ? road : kind === "line-back" ? [-road[0], -road[1]] : kind === "line-side" ? side : [-side[0], -side[1]];
        out[kind] = lineElevation(renderer, buildScene(geo, look, { roof: true, maxFloor: 99, models: null, hide: new Set(["furniture", "car", "services", "lights", "trees"]) }), dir, size);
        continue;
      }
      const evening = kind === "evening";
      const roofOff = kind === "top" || kind === "cutaway";
      const scene = new THREE.Scene();
      scene.background = evening ? duskSky() : look.model ? new THREE.Color("#eeece7") : skyTexture(true);
      scene.environment = env;
      scene.environmentIntensity = evening ? 0.12 : 0.35;
      scene.add(new THREE.HemisphereLight(evening ? "#9fb4e6" : "#e3eef8", evening ? "#5a5240" : "#6b7058", evening ? 0.7 : 0.35));
      // day: warm late-morning sun, crisp shadows; dusk: the last warm light low from the side
      const sun = new THREE.DirectionalLight(evening ? "#ffb98a" : "#fff3e0", evening ? 0.55 : 2.6);
      sun.position.set(cx + 30, evening ? 12 : 50, cz + 25);
      sun.target.position.set(cx, 0, cz);
      sun.castShadow = true;
      sun.shadow.mapSize.set(4096, 4096);
      sun.shadow.normalBias = 0.02;
      Object.assign(sun.shadow.camera, { left: -40, right: 40, top: 40, bottom: -40, near: 1, far: 200 });
      scene.add(sun, sun.target);
      const lawn = texture("grass", evening ? "#3d4a32" : "#8a9c72", 2).clone();
      lawn.repeat.set(200, 200);
      lawn.needsUpdate = true;
      const ground = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), look.model ? MODEL_MATS.flat : new THREE.MeshStandardMaterial({ map: lawn, roughness: 1 }));
      ground.rotation.x = -Math.PI / 2;
      ground.position.y = -0.005;
      ground.receiveShadow = true;
      scene.add(ground);
      const group = buildScene(geo, look, { roof: !roofOff, maxFloor: kind === "top" || kind === "cutaway" ? 0 : 99, evening, models });
      scene.add(group);
      const persp = kind === "hero" || kind === "evening" || kind === "corner" || kind === "rear";
      const flat = !persp;
      // elevations: even light, so the sides facing away from the sun stay readable
      if (flat && !evening) { scene.environmentIntensity = 0.75; for (const o of scene.children) if (o instanceof THREE.HemisphereLight) o.intensity = 0.7; }
      const cam = new THREE.PerspectiveCamera(flat ? 8 : 38, size[0] / size[1], 0.1, 5000);
      const side: [number, number] = [-road[1], road[0]];
      // eye-level-ish corner views like an architect's render; flat views from far away, like elevations
      const top = h + (model.building.roof.kind === "flat" ? 4.3 : 0);  // the stair cabin, its tank stand and the tank above a flat roof
      const fit = Math.max(span, top * 1.35);  // a tall house (two floors, stair cabin, tank) is framed by its height
      const corner = (f: number, s: number, up: number) => cam.position.set(cx + fit * (road[0] * f + side[0] * s), fit * up + 1.6, cz + fit * (road[1] * f + side[1] * s));
      if (kind === "hero") corner(1.5, 0.95, 0.55);
      if (kind === "evening") corner(1.75, 0.7, 0.16);  // eye level from across the road, so the dusk sky shows over the roof
      if (kind === "corner") corner(1.45, -1.0, 0.3);
      if (kind === "rear") corner(-1.45, 1.0, 0.45);
      const ex = (x1 - x0) * MM, ez = (y1 - y0) * MM;  // the house's extent along the world's x and z
      const far = (dx: number, dz: number) => {  // straight on, far away with a long lens, the house filling the frame
        const across = Math.abs(dx) > 0.5 ? ez : ex, tv = Math.tan((8 * Math.PI) / 360), th = tv * (size[0] / size[1]);
        const d = Math.max((across * 0.6) / th, (top * 0.68) / tv) + (Math.abs(dx) > 0.5 ? ex : ez) / 2;
        cam.position.set(cx + dx * d, top / 2, cz + dz * d);
      };
      if (kind === "front") far(road[0], road[1]);
      if (kind === "back") far(-road[0], -road[1]);
      if (kind === "side") far(side[0], side[1]);
      if (kind === "left") far(-side[0], -side[1]);
      if (kind === "top") cam.position.set(cx, span * 11, cz + 0.01);
      if (kind === "cutaway") cam.position.set(cx + span * 5.2 * (road[0] + side[0] * 0.8), span * 6.5, cz + span * 5.2 * (road[1] + side[1] * 0.8));
      cam.lookAt(cx, kind === "top" ? 0 : flat ? top / 2 : top * 0.42, cz);
      if (kind === "corner" || kind === "rear") { cam.fov = 42; cam.updateProjectionMatrix(); }
      if (!roofOff) group.add(landscape(geo, evening));
      if (look.model) whiteModel(group);
      // a palm between the camera and the house would hide it: leave those out of this picture
      const toHouse = new THREE.Vector3(cx, 0, cz).sub(cam.position).setY(0);
      for (const o of [...group.children]) {
        if (o.userData.kind !== "tree") continue;
        const rel = o.position.clone().sub(cam.position).setY(0);
        const along = rel.dot(toHouse.clone().normalize());
        if (along > 0 && along < toHouse.length() && rel.clone().sub(toHouse.clone().normalize().multiplyScalar(along)).length() < span * 0.45) group.remove(o);
      }
      renderer.render(scene, cam);
      out[kind] = renderer.domElement.toDataURL("image/png");
      group.traverse((o) => { if (o instanceof THREE.Mesh) o.geometry.dispose(); });
    }
  } finally {
    renderer.dispose();
  }
  return out;
}

export function House3D({ model, derived, look, onSnapshot }: {
  model: Model; derived: Derived; look: Look; onSnapshot?: (dataUrl: string) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const ctx = useRef<{ renderer: THREE.WebGLRenderer; scene: THREE.Scene; camera: THREE.PerspectiveCamera; controls: OrbitControls;
    lamp: THREE.PointLight; group?: THREE.Group } | null>(null);
  const [roofOn, setRoofOn] = useState(true);
  const [maxFloor, setMaxFloor] = useState(99);
  const [names, setNames] = useState(false);
  const [hide, setHide] = useState<Set<Group3D>>(new Set());
  const [style, setStyle] = useState<Style3D>("real");
  const [models, setModels] = useState<Map<string, THREE.Object3D> | null>(null);
  const [evening, setEvening] = useState(false);
  const [sun, setSun] = useState<{ month: number; hour: number } | null>(null);  // null: the usual flattering light
  const lat = model.plot.location?.lat ?? 10;  // no location set: about the middle of Kerala
  const sunV = sun ? sunDir(lat, sun.month, sun.hour, model.plot.north_angle_deg ?? 0) : null;
  const [scheme, setScheme] = useState(-1);  // -1: the look passed in (the colour pickers in Advanced mode)
  useEffect(() => setScheme(-1), [look]);
  const lookUsed = scheme >= 0 ? SCHEMES[scheme].look : look;
  const toggle = (k: Group3D) => setHide((h) => { const n = new Set(h); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const [lang, , t] = useLang();
  const [walk, setWalk] = useState(false);
  const [room, setRoom] = useState(0);
  // first-person walk: yaw / pitch in radians, keys or on-screen buttons held down
  const look3 = useRef({ yaw: 0, pitch: 0, keys: new Set<string>(), drag: null as null | { x: number; y: number } });
  const [error, setError] = useState("");
  const geo = useMemo(() => buildHouse(model, derived), [model, derived]);
  const floors = model.building.floors.length;

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    } catch (e) {
      setError(`3D preview needs WebGL, which is not available in this browser (${(e as Error).message}).`);
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.NeutralToneMapping;
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#dfe7ee");
    scene.environment = daylightEnv(renderer);
    scene.environmentIntensity = 0.35;
    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 2000);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    scene.add(new THREE.HemisphereLight("#ffffff", "#8a8070", 0.35));
    const sun = new THREE.DirectionalLight("#fff3e0", 2.4);
    sun.position.set(30, 50, 20);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.normalBias = 0.02;
    Object.assign(sun.shadow.camera, { left: -40, right: 40, top: 40, bottom: -40, near: 1, far: 200 });
    scene.add(sun);
    scene.add(sun.target);
    // soft light carried with the camera, switched on while walking inside
    const lamp = new THREE.PointLight("#fff4e0", 0, 12, 1.2);
    camera.add(lamp);
    scene.add(camera);
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), new THREE.MeshStandardMaterial({ color: "#b9c7a8", roughness: 1 }));
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.005;
    ground.receiveShadow = true;
    ground.userData.kind = "ground";
    scene.add(ground);
    ctx.current = { renderer, scene, camera, controls, lamp };
    // for automated visual checks: look from a point to a point, both in plan millimetres [x, y, height]
    (window as unknown as { kbpLook?: (eye: number[], at: number[]) => void }).kbpLook = (eye, at) => {
      camera.position.set(eye[0] * MM, eye[2] * MM, -eye[1] * MM);
      controls.target.set(at[0] * MM, at[2] * MM, -at[1] * MM);
      controls.update();
    };
    (window as unknown as { kbpCamera?: () => number[] }).kbpCamera = () => [camera.position.x / MM, -camera.position.z / MM, camera.position.y / MM];
    const resize = () => {
      const r = el.getBoundingClientRect();
      renderer.setSize(r.width, r.height);
      camera.aspect = r.width / Math.max(r.height, 1);
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    resize();
    let raf = 0;
    let last = performance.now();
    const walkRay = new THREE.Raycaster();
    const loop = () => {
      const now = performance.now();
      const dt = Math.min((now - last) / 1000, 0.1);
      last = now;
      if (controls.enabled) controls.update();
      else {  // walking: 1.2 m/s, turning 70 degrees/s
        const st = look3.current;
        const k = st.keys;
        if (k.has("left")) st.yaw += 1.2 * dt;
        if (k.has("right")) st.yaw -= 1.2 * dt;
        const step = (k.has("fwd") ? 1 : 0) - (k.has("back") ? 1 : 0);
        const group = ctx.current?.group;
        if (step && group) {
          const dir = new THREE.Vector3(-Math.sin(st.yaw) * step, 0, -Math.cos(st.yaw) * step);
          const move = 1.2 * dt;
          // stop 35 cm before walls, windows, doors and the compound wall; open doorways stay passable
          const blocked = [0, -1.1, -1.35].some((dy) => {
            walkRay.set(camera.position.clone().add(new THREE.Vector3(0, dy, 0)), dir);
            walkRay.far = move + 0.35;
            return walkRay.intersectObject(group, true).some((h) => BLOCKING.has(h.object.userData.kind));
          });
          if (!blocked) camera.position.addScaledVector(dir, move);
        }
        // stand on whatever is underfoot: floor, step, landing, terrace; so the stairs can be walked up and down
        if (group) {
          floorRay.set(camera.position.clone().add(new THREE.Vector3(0, -1.6 + 0.45, 0)), DOWN);  // from knee height: one step up is found
          floorRay.far = 4;
          const hit = floorRay.intersectObject(group, true).find((h) => WALKABLE.has(h.object.userData.kind));
          if (hit) {
            const target = hit.point.y + 1.6;
            camera.position.y += (target - camera.position.y) * Math.min(1, dt * 8);
          }
        }
        camera.rotation.set(st.pitch, st.yaw, 0, "YXZ");
      }
      renderer.render(scene, camera);
      raf = requestAnimationFrame(loop);
    };
    loop();
    const keyMap: Record<string, string> = { ArrowUp: "fwd", KeyW: "fwd", ArrowDown: "back", KeyS: "back", ArrowLeft: "left", KeyA: "left", ArrowRight: "right", KeyD: "right" };
    const down = (e: KeyboardEvent) => { if (!controls.enabled && keyMap[e.code]) { look3.current.keys.add(keyMap[e.code]); e.preventDefault(); } };
    const up = (e: KeyboardEvent) => { if (keyMap[e.code]) look3.current.keys.delete(keyMap[e.code]); };
    const pd = (e: PointerEvent) => { if (!controls.enabled) look3.current.drag = { x: e.clientX, y: e.clientY }; };
    const pm = (e: PointerEvent) => {
      const st = look3.current;
      if (controls.enabled || !st.drag) return;
      st.yaw += (e.clientX - st.drag.x) * 0.005;
      st.pitch = Math.max(-1.2, Math.min(1.2, st.pitch + (e.clientY - st.drag.y) * 0.005));
      st.drag = { x: e.clientX, y: e.clientY };
    };
    const pu = () => { look3.current.drag = null; };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    renderer.domElement.addEventListener("pointerdown", pd);
    window.addEventListener("pointermove", pm);
    window.addEventListener("pointerup", pu);
    return () => {
      cancelAnimationFrame(raf); ro.disconnect(); controls.dispose(); renderer.dispose(); el.removeChild(renderer.domElement); ctx.current = null;
      window.removeEventListener("keydown", down); window.removeEventListener("keyup", up);
      window.removeEventListener("pointermove", pm); window.removeEventListener("pointerup", pu);
    };
  }, []);

  // rebuild the house whenever the model geometry or the display options change
  useEffect(() => {
    const c = ctx.current;
    if (!c) return;
    if (c.group) { c.scene.remove(c.group); c.group.traverse((o) => { if (o instanceof THREE.Mesh) o.geometry.dispose(); }); }
    c.group = buildScene(geo, lookUsed, { roof: roofOn, maxFloor, names, hide, evening, style, models });
    c.scene.add(c.group);
    // evening: dim sky and sun so the room lights show
    c.scene.background = evening ? duskSky() : lookUsed.model ? new THREE.Color("#eeece7") : skyTexture();
    const ground = c.scene.children.find((o) => o.userData.kind === "ground") as THREE.Mesh | undefined;
    if (ground) (ground.material as THREE.MeshStandardMaterial).color.set(lookUsed.model ? "#dedad2" : "#b9c7a8");
    c.scene.environmentIntensity = evening ? 0.06 : 0.35;
    for (const o of c.scene.children) {
      if (o instanceof THREE.HemisphereLight) o.intensity = evening ? 0.25 : 0.35;
    }
  }, [geo, lookUsed, roofOn, maxFloor, names, hide, evening, style, models]);
  // the sun: its own effect, so dragging the time slider does not rebuild the house
  useEffect(() => {
    const light = ctx.current?.scene.children.find((o) => o instanceof THREE.DirectionalLight) as THREE.DirectionalLight | undefined;
    if (!light) return;
    light.intensity = evening ? 0.15 : sunV && sunV[2] <= 0 ? 0 : 2.4;
    if (!isFinite(geo.bounds[0])) return;  // keep the sun's shadow box on the house
    const cx = ((geo.bounds[0] + geo.bounds[2]) / 2) * MM, cz = (-(geo.bounds[1] + geo.bounds[3]) / 2) * MM;
    // three.js: x = sheet x, y = up, z = -sheet y
    if (sunV) light.position.set(cx + sunV[0] * 60, Math.max(sunV[2], 0.02) * 60, cz - sunV[1] * 60);
    else light.position.set(cx + 30, 50, cz + 20);
    light.target.position.set(cx, 0, cz);
  }, [geo, evening, sunV?.join()]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const names = [...new Set(geo.boxes.flatMap((b) => (b.model ? [b.model] : [])))];
    let live = true;
    loadModels(names).then((m) => { if (live && m) setModels(new Map(m)); }).catch(() => undefined);
    return () => { live = false; };
  }, [geo]);

  // stand in a room at eye height (1.6 m above its floor)
  const goTo = (idx: number) => {
    const c = ctx.current;
    const l = geo.labels[idx];
    if (!c || !l) return;
    c.controls.enabled = false;
    c.camera.near = 0.05;
    c.camera.fov = 75;
    c.camera.updateProjectionMatrix();
    c.lamp.intensity = 6;
    const stand = l.walk?.at ?? l.at;
    const eye = new THREE.Vector3(stand[0] * MM, (l.z + 1600) * MM, -stand[1] * MM);
    // do not stand inside the dining table or the car: try spots around the room centre until the floor below is clear
    const down = new THREE.Raycaster();
    const clear = (p: THREE.Vector3) => {
      down.set(p, new THREE.Vector3(0, -1, 0));
      down.far = 1.7;
      return !down.intersectObject(c.group ?? new THREE.Group(), true).some((h) => h.object.userData.kind === "car" || h.object.userData.kind === "furniture");
    };
    for (const r of l.walk ? [0] : [0, 0.9, 1.6, 2.4]) {
      const spot = [0, 1, 2, 3, 4, 5, 6, 7].map((k) => eye.clone().add(new THREE.Vector3(Math.cos(k * Math.PI / 4) * r, 0, Math.sin(k * Math.PI / 4) * r))).find(clear);
      if (spot) { eye.copy(spot); break; }
    }
    c.camera.position.copy(eye);
    // face the longest view that ends on something inside the house (a ray that hits nothing looks out of a door)
    const [x0, y0, x1, y1] = geo.bounds;
    const dx = ((x0 + x1) / 2) * MM - eye.x, dz = (-(y0 + y1) / 2) * MM - eye.z;
    let yaw = Math.hypot(dx, dz) > 0.5 ? Math.atan2(-dx, -dz) : 0, far = 0;
    const ray = new THREE.Raycaster();
    for (let k = 0; k < 16 && c.group; k++) {
      const a = (k / 16) * Math.PI * 2;
      ray.set(eye, new THREE.Vector3(-Math.sin(a), 0, -Math.cos(a)));
      const hit = ray.intersectObject(c.group, true).find((h) => BLOCKING.has(h.object.userData.kind));
      if (hit && hit.distance < 15 && hit.distance > far) { far = hit.distance; yaw = a; }
    }
    if (l.walk) {  // a staircase: face the first step
      const wdx = l.walk.look[0] * MM - eye.x, wdz = -l.walk.look[1] * MM - eye.z;
      yaw = Math.atan2(-wdx, -wdz);
    }
    look3.current.yaw = yaw;
    look3.current.pitch = -0.08;
    setRoom(idx);
    setMaxFloor(99);
  };
  const startWalk = () => { setWalk(true); setRoofOn(true); setNames(false); goTo(Math.max(0, geo.labels.findIndex((l) => /living/i.test(l.text)))); };
  const stopWalk = () => {
    const c = ctx.current;
    setWalk(false);
    look3.current.keys.clear();
    if (c) { c.controls.enabled = true; c.camera.near = 0.1; c.camera.updateProjectionMatrix(); c.lamp.intensity = 0; }
    view("exterior");
  };
  const hold = (k: string) => ({
    onPointerDown: () => look3.current.keys.add(k), onPointerUp: () => look3.current.keys.delete(k),
    onPointerLeave: () => look3.current.keys.delete(k),
  });

  const view = (kind: "exterior" | "interior" | "top" | "axo" | "facade") => {
    const c = ctx.current;
    if (!c || !isFinite(geo.bounds[0])) return;
    const [x0, y0, x1, y1] = geo.bounds;
    const cx = ((x0 + x1) / 2) * MM, cz = (-(y0 + y1) / 2) * MM, size = Math.max(x1 - x0, y1 - y0) * MM;
    // axonometric and facade use a long lens from far away, so lines stay (nearly) parallel like a drawing
    const flat = kind === "axo" || kind === "facade";
    c.camera.fov = flat ? 8 : 45;
    c.camera.far = flat ? 5000 : 2000;
    c.camera.updateProjectionMatrix();
    const road = ({ S: [0, 1], N: [0, -1], E: [1, 0], W: [-1, 0] } as Record<string, [number, number]>)[model.plot.road_side ?? "S"] ?? [0, 1];
    const lift = style === "exploded" ? (floors * EXPLODE) / 2 : 0;
    if (kind === "axo") {
      c.controls.target.set(cx, geo.height * MM / 2 + lift, cz);
      const k = style === "exploded" ? 9 : 7.5;
      c.camera.position.set(cx + size * k * (road[0] || 0.7), size * k + lift, cz + size * k * (road[1] || 0.7));
      c.controls.update();
      return;
    }
    if (kind === "facade") {  // straight on from the road, like the elevation on the drawing sheet
      setRoofOn(true);
      c.controls.target.set(cx, geo.height * MM / 2 + lift, cz);
      c.camera.position.set(cx + road[0] * size * 9.5, geo.height * MM / 2 + lift, cz + road[1] * size * 9.5);
      c.controls.update();
      return;
    }
    c.controls.target.set(cx, (kind === "interior" ? 1.2 : geo.height * MM / 2) + lift, cz);
    if (kind === "exterior") {  // look at the front (road side) from slightly to one side
      const [fx, fz] = ({ S: [0.6, 1.4], N: [-0.6, -1.4], E: [1.4, -0.6], W: [-1.4, 0.6] } as Record<string, [number, number]>)[model.plot.road_side ?? "S"] ?? [0.6, 1.4];
      // the house's bounding sphere (roof, stair cabin and tank allowed for) fitted in the narrower of the two view angles
      const tall = geo.height * MM + 3, r = 0.5 * Math.hypot((x1 - x0) * MM, (y1 - y0) * MM, tall);
      const half = Math.min(c.camera.fov / 2, (Math.atan(Math.tan((c.camera.fov * Math.PI) / 360) * c.camera.aspect) * 180) / Math.PI);
      const dist = (r / Math.sin((half * Math.PI) / 180)) * 1.08;
      const dir = new THREE.Vector3(fx, 0.42, fz).normalize();
      c.controls.target.set(cx, tall * 0.3 + lift, cz);  // aimed low: the house sits above the options panel at the foot of the view
      c.camera.position.set(cx + dir.x * dist, tall * 0.3 + lift + dir.y * dist, cz + dir.z * dist);
    }
    if (kind === "top") c.camera.position.set(cx, size * 1.8, cz + 0.01);
    if (kind === "interior") { setRoofOn(false); c.camera.position.set(cx + size * 0.5, size * 1.0, cz + size * 0.5); }
    c.controls.update();
  };
  useEffect(() => { const t = setTimeout(() => view("exterior"), 30); return () => clearTimeout(t); }, [derived.floors.length]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="cad" style={{ background: "#dfe7ee" }}>
      <div className="cad-tools" role="toolbar" aria-label="3D view controls">
        {walk ? (<>
          <button className="btn sm primary" onClick={stopWalk}>{t("leaveHouse")}</button>
          <select className="input" style={{ height: 26, width: 200 }} aria-label="Go to room" value={room} onChange={(e) => goTo(Number(e.target.value))}>
            {geo.labels.map((l, i) => <option key={i} value={i}>{model.building.floors.length > 1 ? `${model.building.floors[l.floor]?.name}: ` : ""}{l.text}</option>)}
          </select>
        </>) : (<>
          <button className="btn sm" onClick={() => view("exterior")}>{t("exterior")}</button>
          <button className="btn sm" onClick={startWalk} disabled={!geo.labels.length}>{t("walkInside")}</button>
          <button className="btn sm" onClick={() => view("interior")}>{t("roofOff")}</button>
          <button className="btn sm" onClick={() => view("top")}>{t("topView")}</button>
          <button className="btn sm" onClick={() => view("axo")}>{t("axo")}</button>
          <button className="btn sm" onClick={() => view("facade")}>{t("facade")}</button>
          <select className="input" style={{ height: 26, width: "auto" }} aria-label={t("style3d")} value={style}
            onChange={(e) => { const s = e.target.value as Style3D; setStyle(s); if (s !== "real") setRoofOn(s === "exploded"); }}>
            <option value="real">{t("styleReal")}</option>
            <option value="zones">{t("styleZones")}</option>
            <option value="exploded">{t("styleExploded")}</option>
          </select>
          <label className="check small" style={{ padding: "0 6px" }}><input type="checkbox" checked={roofOn} onChange={(e) => setRoofOn(e.target.checked)} />{t("roof")}</label>
          <label className="check small" style={{ padding: "0 6px" }}><input type="checkbox" checked={names} onChange={(e) => setNames(e.target.checked)} />{t("roomNames")}</label>
        </>)}
        {floors > 1 && (
          <select className="input" style={{ height: 26, width: "auto", minWidth: 170 }} aria-label="Floors shown" value={Math.min(maxFloor, floors - 1)} onChange={(e) => setMaxFloor(Number(e.target.value))}>
            {model.building.floors.map((f, i) => <option key={f.id} value={i}>{lang === "ml" ? `${FLOOR_ML[f.name] ?? f.name} വരെ` : `Up to ${f.name}`}</option>)}
          </select>
        )}
        {onSnapshot && <button className="btn sm" onClick={() => ctx.current && onSnapshot(ctx.current.renderer.domElement.toDataURL("image/png"))}>Save PNG</button>}
      </div>
      {style === "zones" && (
        <div className="zone-legend" aria-label={t("styleZones")}>
          {(["zonePublic", "zonePrivate", "zoneService", "zoneMove"] as const).map((k) => (
            <span key={k}><i style={{ background: Object.values(ZONE).find((z) => z.key === k)!.colour }} />{t(k)}</span>
          ))}
        </div>
      )}
      <div className="cad-tools house-options" role="group" aria-label={t("show3d")}>
        {(["furniture", "car", "services", "lights", "trees"] as Group3D[]).map((k) => (
          <label key={k} className="check small"><input type="checkbox" checked={!hide.has(k)} onChange={() => toggle(k)} />{t(`show_${k}`)}</label>
        ))}
        <label className="check small"><input type="checkbox" checked={evening} onChange={(e) => setEvening(e.target.checked)} />{t("evening")}</label>
        <span className="row small" style={{ gap: 6 }} title={t("sunHelp")} data-testid="sun-controls">
          <select className="input" style={{ height: 26, width: "auto" }} aria-label={t("sunMonth")} value={sun?.month ?? 0}
            onChange={(e) => { const m = Number(e.target.value); setSun(m ? { month: m, hour: sun?.hour ?? 16 } : null); if (m) setEvening(false); }}>
            <option value={0}>{t("sunUsual")}</option>
            {Array.from({ length: 12 }, (_, i) => <option key={i} value={i + 1}>{t("sunIn")} {new Date(2024, i, 15).toLocaleString(lang === "ml" ? "ml-IN" : "en-IN", { month: "long" })}</option>)}
          </select>
          {sun && <>
            <input type="range" min={6} max={18} step={0.5} value={sun.hour} aria-label={t("sunHour")} style={{ width: 110 }}
              onChange={(e) => setSun({ ...sun, hour: Number(e.target.value) })} />
            <span className="mono" aria-live="polite">{`${Math.floor(sun.hour)}:${sun.hour % 1 ? "30" : "00"}`}{sunV && sunV[2] <= 0 ? ` ${t("sunDown")}` : ""}</span>
          </>}
        </span>
        <select className="input" style={{ height: 26, width: 170 }} aria-label={t("colours")} value={scheme} onChange={(e) => setScheme(Number(e.target.value))}>
          <option value={-1}>{t("colours")}</option>
          {SCHEMES.map((s, i) => <option key={s.key} value={i}>{t(s.key)}</option>)}
        </select>
        {!walk && <button className="btn sm" title={t("glbHelp")} onClick={() => {
          const g = ctx.current?.group;
          if (!g) return;
          // what is on screen, as one binary glTF (metres, Y up): SketchUp File > Import, Blender, Windows 3D Viewer
          new GLTFExporter().parse(g, (res) => {
            const a = document.createElement("a");
            a.href = URL.createObjectURL(new Blob([res as ArrayBuffer], { type: "model/gltf-binary" }));
            a.download = `${(model.project.name || "house").replace(/[^\w-]+/g, "_")}_3d.glb`;
            a.click();
            setTimeout(() => URL.revokeObjectURL(a.href), 10000);
          }, (err) => setError(String(err)), { binary: true, onlyVisible: true });
        }}>{t("glb")}</button>}
      </div>
      {error ? <div className="center-screen"><div className="notice err" role="alert">{error}</div></div> : <div ref={host} style={{ position: "absolute", inset: 0 }} data-testid="house3d"
        data-bounds={JSON.stringify(geo.bounds.map((v) => Math.round(v)))} data-walls={geo.extrusions.filter((e) => e.kind === "wall").length}
        data-wall-signature={wallSignature(geo.extrusions.filter((e) => e.kind === "wall").map((e) => e.rings))} />}
      {walk && (
        <div className="walk-pad" role="group" aria-label="Walk controls">
          <button className="btn" aria-label="Turn left" {...hold("left")}>⟲</button>
          <div className="col" style={{ gap: 6 }}>
            <button className="btn" aria-label="Walk forward" {...hold("fwd")}>▲</button>
            <button className="btn" aria-label="Walk back" {...hold("back")}>▼</button>
          </div>
          <button className="btn" aria-label="Turn right" {...hold("right")}>⟳</button>
        </div>
      )}
      <div className="cad-status"><span>{walk ? t("walkHelp")
        : t("view3dHelp")}</span>
        <span className="grow" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{geo.notes.map((n) => (n.startsWith("Wall heights, slab thickness") ? t("view3dNote") : n)).join(" ")}</span></div>
    </div>
  );
}
