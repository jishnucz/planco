import * as THREE from "three";

/** Fixes for the car model (public/models/car.glb, front at +z): its "lamp" parts are only the tail lamps at the back, its
 *  headlamps are drawn in the black trim (so they read as black), and its brown interior shows through the grille.
 *  Tail lamps turn red; the trim's forward-facing faces in the two headlamp areas get a lit lens; the interior in front of
 *  the windscreen is dropped. Areas measured from the model: headlamps |x| 0.42-0.96 m, y 0.66-0.92 m, front of z 2.4 m. */
export function fixCar(root: THREE.Object3D) {
  const lens = new THREE.MeshStandardMaterial({ name: "headlamp", color: "#dde1e2", emissive: "#fff4dc", emissiveIntensity: 0.28, roughness: 0.08, metalness: 0.3 });
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), n = new THREE.Vector3();
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh || Array.isArray(m.material)) return;
    const mat = m.material as THREE.MeshStandardMaterial;
    if (mat.name === "lamp") { mat.color.set("#a8241c"); mat.emissive.set("#4a0c08"); return; }
    if (mat.name !== "dark" && mat.name !== "interior") return;
    const g = m.geometry, pos = g.getAttribute("position"), idx = g.getIndex();
    const count = idx ? idx.count : pos.count;
    const keep: number[] = [], lit: number[] = [];
    for (let k = 0; k < count; k += 3) {
      const t = idx ? [idx.getX(k), idx.getX(k + 1), idx.getX(k + 2)] : [k, k + 1, k + 2];
      a.fromBufferAttribute(pos, t[0]); b.fromBufferAttribute(pos, t[1]); c.fromBufferAttribute(pos, t[2]);
      const cx = Math.abs(a.x + b.x + c.x) / 3, cy = (a.y + b.y + c.y) / 3, cz = (a.z + b.z + c.z) / 3;
      if (mat.name === "interior") { if (cz <= 2.3) keep.push(...t); continue; }
      n.subVectors(b, a).cross(c.clone().sub(a)).normalize();
      if (cz > 2.4 && cx > 0.42 && cx < 0.96 && cy > 0.66 && cy < 0.92 && n.z > 0.5) lit.push(...t);
      else keep.push(...t);
    }
    g.setIndex([...keep, ...lit]);
    g.clearGroups();
    g.addGroup(0, keep.length, 0);
    if (lit.length) { g.addGroup(keep.length, lit.length, 1); m.material = [mat, lens]; }
  });
}
