import {
  DataTexture, LinearFilter, Mesh, MeshToonMaterial, NearestFilter, RedFormat, Vector3, type BufferGeometry,
  type MeshToonMaterialParameters, type Object3D, type SkinnedMesh,
} from "three";
import { SLOTS, type Slot } from "../lowpoly/daylight";

// Three light bands, like a cel-shaded diorama: shade, half-light, full sun.
const BANDS = new DataTexture(new Uint8Array([110, 190, 255]), 3, 1, RedFormat);
BANDS.minFilter = BANDS.magFilter = NearestFilter;
BANDS.needsUpdate = true;

// Faceted, one normal per face like the Blender models; the toon shader honours flatShading though its types omit it.
export const toon = (params: MeshToonMaterialParameters) =>
  Object.assign(new MeshToonMaterial({ ...params, gradientMap: BANDS }), { flatShading: true });

/** Shared clock for the trees' wind, advanced by the scene each frame. */
export const wind = { value: 0 };

// Tree tops sway with the wind, more the higher the vertex, each tree out of step with its neighbours.
function sway(material: MeshToonMaterial) {
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uWind = wind;
    shader.vertexShader = `uniform float uWind;\n${shader.vertexShader}`.replace(
      "#include <begin_vertex>",
      `#include <begin_vertex>
      #ifdef USE_INSTANCING
        vec2 root = instanceMatrix[3].xz;
      #else
        vec2 root = vec2(0.0);
      #endif
      float bend = max(position.y, 0.0) * 0.035;
      transformed.x += sin(uWind * 1.3 + root.x * 0.4 + root.y * 0.3) * bend;
      transformed.z += cos(uWind * 1.1 + root.x * 0.3) * bend * 0.6;`,
    );
  };
}

// The Swedish flag ripples in the same wind: waves run out along the cloth from the pole (its local x, 0 to 1.8),
// growing toward the free end, so the edge on the pole and the ball on top stay still.
function flutter(material: MeshToonMaterial) {
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uWind = wind;
    shader.vertexShader = `uniform float uWind;\n${shader.vertexShader}`.replace(
      "#include <begin_vertex>",
      `#include <begin_vertex>
      float along = max(position.x, 0.0);
      transformed.z += sin(uWind * 4.0 - along * 3.5) * along * 0.12;
      transformed.y += sin(uWind * 3.0 - along * 2.5) * along * 0.03;`,
    );
  };
}

// The mountains' own haze, in place of the scene's fog, which fades everything to the horizon's colour by 260 and
// washed the ridges (250 to 430 away) into flat cut-outs. Thick at each ridge's foot, so it stands clear of the ridge
// behind; thinning up its flanks (to a height that grows with distance, as the farther ridges are taller); and a veil
// that thickens with distance over the whole of it.
const MOUNTAIN = (slot: Slot) => slot.startsWith("ridge") || slot === "snow";
// The mountains are lit smoothly, not in the scene's three bands: each facet keeps its own shade, as in the reference
// (art/references/upgrade-path-*.png), where three bands merged neighbouring facets into flat patches.
const RAMP = new DataTexture(new Uint8Array([95, 150, 210, 255]), 4, 1, RedFormat);
RAMP.minFilter = RAMP.magFilter = LinearFilter;
RAMP.needsUpdate = true;
function haze(material: MeshToonMaterial) {
  material.onBeforeCompile = (shader) => {
    shader.vertexShader = `varying float vHazeY;\n${shader.vertexShader}`.replace(
      "#include <fog_vertex>",
      `#include <fog_vertex>
      #ifdef USE_INSTANCING
        vHazeY = (modelMatrix * instanceMatrix * vec4(transformed, 1.0)).y; // the conifers on their flanks
      #else
        vHazeY = (modelMatrix * vec4(transformed, 1.0)).y;
      #endif`,
    );
    shader.fragmentShader = `varying float vHazeY;\n${shader.fragmentShader}`.replace(
      "#include <fog_fragment>",
      `#ifdef USE_FOG
        float foot = 1.0 - smoothstep(-8.0, vFogDepth * 0.06, vHazeY);
        float veil = smoothstep(200.0, 560.0, vFogDepth) * 0.38;
        gl_FragColor.rgb = mix(gl_FragColor.rgb, fogColor, veil + (1.0 - veil) * foot * 0.85);
      #endif`,
    );
  };
}

// The signs' lettering and Deloitte's green dot: painted, not lit from within, but their shade stays light, so a sign
// facing away from the sun still reads.
const LETTERING = new DataTexture(new Uint8Array([185, 225, 255]), 3, 1, RedFormat);
LETTERING.minFilter = LETTERING.magFilter = NearestFilter;
LETTERING.needsUpdate = true;
const PAINTED: Slot[] = ["letters", "sign_green"];

// Blender exports both models without normals, since the classic walk draws them unlit (tools/blender/lowpoly).
const lit = (m: Mesh) => m.geometry.attributes.normal || m.geometry.computeVertexNormals();

/** The scene lit and cel-shaded: Blender's baked tones stay in the vertex colours, the time of day sets each slot's
 * colour, and the sun now shades and shadows them. Safe to run twice on the same model, like lowpoly/materials.ts. */
export function toonScene(root: Object3D): Map<Slot, MeshToonMaterial> {
  const bySlot = new Map<Slot, MeshToonMaterial>();
  root.traverse((o) => {
    const m = o as Mesh;
    if (!m.isMesh) return;
    const name = (m.material as MeshToonMaterial).name as Slot;
    if (!SLOTS.includes(name)) return;
    lit(m);
    if (!bySlot.has(name)) {
      const reuse = (m.material as MeshToonMaterial).isMeshToonMaterial ? (m.material as MeshToonMaterial) : null;
      const material = reuse ?? toon({ name, vertexColors: true });
      if (!reuse && PAINTED.includes(name)) material.gradientMap = LETTERING;
      if (!reuse && name === "tree") sway(material);
      if (!reuse && (name === "flag_blue" || name === "flag_yellow")) flutter(material);
      if (!reuse && MOUNTAIN(name)) {
        haze(material);
        material.gradientMap = RAMP;
      }
      bySlot.set(name, material);
    }
    m.material = bySlot.get(name)!;
    m.castShadow = !MOUNTAIN(name);
    m.receiveShadow = true;
  });
  return bySlot;
}

// He's shaded softly, not in hard facets: two wide bands blended at the edge, light enough that his dark jacket and
// hair keep their shape in shade.
const SOFT = new DataTexture(new Uint8Array([150, 205, 255]), 3, 1, RedFormat);
SOFT.minFilter = SOFT.magFilter = LinearFilter;
SOFT.needsUpdate = true;

/** Smooth normals across the AI mesh's split vertices (same place, same normal), so light rolls over him. */
function smooth(g: BufferGeometry) {
  g.computeVertexNormals();
  const pos = g.attributes.position;
  const nor = g.attributes.normal;
  const sums = new Map<string, Vector3>();
  const key = (i: number) => `${pos.getX(i).toFixed(4)},${pos.getY(i).toFixed(4)},${pos.getZ(i).toFixed(4)}`;
  for (let i = 0; i < pos.count; i++) {
    const k = key(i);
    if (!sums.has(k)) sums.set(k, new Vector3());
    sums.get(k)!.add(new Vector3(nor.getX(i), nor.getY(i), nor.getZ(i)));
  }
  for (let i = 0; i < pos.count; i++) {
    const n = sums.get(key(i))!.clone().normalize();
    nor.setXYZ(i, n.x, n.y, n.z);
  }
}

/** The walker in his own colours (the texture baked from his Tripo model, eyes and brows included), softly shaded
 * and casting his shadow. */
export function toonFigure(root: Object3D): void {
  const meshes: SkinnedMesh[] = [];
  root.traverse((o) => {
    if ((o as SkinnedMesh).isSkinnedMesh) meshes.push(o as SkinnedMesh);
  });
  for (const m of meshes) {
    m.frustumCulled = false; // skinned: its bind-pose bounds don't follow the walk
    m.castShadow = true;
    const current = m.material as MeshToonMaterial;
    if (current.userData.figure) continue; // done on an earlier run (React runs this twice in development)
    smooth(m.geometry);
    const { name, color, map } = current;
    m.material = new MeshToonMaterial({ name, color, map, gradientMap: SOFT });
    m.material.userData.figure = true;
  }
}
