/** Terrain diamonds, color-block meshes, and the animated casino. */

import * as THREE from "three/webgpu";
import { DEFAULT_CELL, diamondVerticesWorld } from "./grid.js";

export const MAX_ANIMATED_LIGHTS = 2;

const TERRAIN_TILE = {
  sea: "../assets/tiles/sea-01.png",
  shallow: "../assets/tiles/shallow-01.png",
  dirt: "../assets/tiles/dirt-01.png",
  grass: "../assets/tiles/grass-01.png",
};

export function makeDiamondGeometry(cell = DEFAULT_CELL) {
  const verts = diamondVerticesWorld(0, 0, cell);
  const positions = new Float32Array([
    verts[0].x, verts[0].y, verts[0].z,
    verts[1].x, verts[1].y, verts[1].z,
    verts[2].x, verts[2].y, verts[2].z,
    verts[3].x, verts[3].y, verts[3].z,
  ]);
  const uvs = new Float32Array([
    0.5, 0.0,
    1.0, 0.5,
    0.5, 1.0,
    0.0, 0.5,
  ]);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geo.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
  geo.setIndex([0, 3, 2, 0, 2, 1]);
  geo.computeVertexNormals();
  return geo;
}

export async function loadTerrainTextures(loader) {
  const textures = {};
  await Promise.all(
    Object.entries(TERRAIN_TILE).map(async ([key, url]) => {
      const tex = await loader.loadAsync(url);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = 4;
      textures[key] = tex;
    }),
  );
  return textures;
}

export function makeTerrainMesh(geometry, texture, fallbackColor) {
  const mat = texture
    ? new THREE.MeshBasicMaterial({
        map: texture,
        transparent: true,
        alphaTest: 0.08,
        side: THREE.DoubleSide,
        depthWrite: true,
      })
    : new THREE.MeshBasicMaterial({
        color: fallbackColor,
        side: THREE.DoubleSide,
      });
  const mesh = new THREE.Mesh(geometry, mat);
  mesh.raycast = () => {};
  return mesh;
}

function rgb(color) {
  return new THREE.Color(color[0] / 255, color[1] / 255, color[2] / 255);
}

function dottedOverlay(mesh, color, count = 80) {
  const pos = mesh.geometry.attributes.position;
  const pts = [];
  const n = pos.count;
  for (let i = 0; i < count; i += 1) {
    const a = (i * 17) % n;
    pts.push(pos.getX(a), pos.getY(a), pos.getZ(a));
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  const points = new THREE.Points(
    geo,
    new THREE.PointsMaterial({
      color,
      size: 3.2,
      sizeAttenuation: true,
      transparent: true,
      opacity: 0.85,
      depthWrite: false,
    }),
  );
  points.raycast = () => {};
  return points;
}

export function makeColorBlock(color, cell = DEFAULT_CELL, height = 22) {
  const group = new THREE.Group();
  const w = cell * 0.42;
  const d = cell * 0.28;
  const body = new THREE.Mesh(
    new THREE.BoxGeometry(w, height, d),
    new THREE.MeshStandardMaterial({
      color: rgb(color),
      roughness: 0.72,
      metalness: 0.08,
    }),
  );
  body.position.set(0, height / 2, cell * 0.08);
  body.raycast = () => {};
  group.add(body);
  group.add(dottedOverlay(body, rgb(color), 70));
  group.userData.kind = "color-block";
  return group;
}

export function makeMonsterMesh(color, cell = DEFAULT_CELL) {
  const group = new THREE.Group();
  const size = cell * 0.18;
  const body = new THREE.Mesh(
    new THREE.BoxGeometry(size, size, size),
    new THREE.MeshStandardMaterial({
      color: rgb(color),
      roughness: 0.55,
      metalness: 0.05,
    }),
  );
  body.position.y = size / 2 + 1;
  body.raycast = () => {};
  group.add(body);
  group.add(dottedOverlay(body, rgb(color), 36));
  return group;
}

export function makeCasino(cell = DEFAULT_CELL) {
  const group = new THREE.Group();
  const hallW = cell * 0.86;
  const hallD = cell * 0.42;
  const hallH = cell * 0.38;

  const hall = new THREE.Mesh(
    new THREE.BoxGeometry(hallW, hallH, hallD),
    new THREE.MeshStandardMaterial({
      color: 0xa84860,
      roughness: 0.48,
      metalness: 0.18,
    }),
  );
  hall.position.set(0, hallH / 2, cell * 0.12);
  hall.raycast = () => {};
  group.add(hall);

  const roof = new THREE.Mesh(
    new THREE.BoxGeometry(hallW * 1.04, cell * 0.05, hallD * 1.08),
    new THREE.MeshStandardMaterial({ color: 0x5a2030, roughness: 0.6 }),
  );
  roof.position.set(0, hallH + cell * 0.02, cell * 0.12);
  roof.raycast = () => {};
  group.add(roof);

  const sign = new THREE.Mesh(
    new THREE.BoxGeometry(hallW * 0.78, cell * 0.12, cell * 0.04),
    new THREE.MeshStandardMaterial({
      color: 0xffd36a,
      emissive: 0xffb020,
      emissiveIntensity: 0.8,
      roughness: 0.35,
    }),
  );
  sign.position.set(0, hallH + cell * 0.12, cell * 0.12 + hallD / 2 + 1);
  sign.raycast = () => {};
  group.add(sign);

  const signGlow = new THREE.PointLight(0xffc14d, 0, cell * 1.6, 2);
  signGlow.position.copy(sign.position);
  group.add(signGlow);

  const beamPivot = new THREE.Group();
  beamPivot.position.set(0, 1.5, cell * 0.28);
  const beamHeight = cell * 1.85;
  const beam = new THREE.Mesh(
    new THREE.CylinderGeometry(cell * 0.035, cell * 0.11, beamHeight, 12, 1, true),
    new THREE.MeshBasicMaterial({
      color: 0xffe6a0,
      transparent: true,
      opacity: 0.38,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      side: THREE.DoubleSide,
    }),
  );
  beam.position.y = beamHeight / 2;
  beam.raycast = () => {};
  beamPivot.add(beam);

  const beamCore = new THREE.Mesh(
    new THREE.CylinderGeometry(cell * 0.012, cell * 0.04, beamHeight, 8, 1, true),
    new THREE.MeshBasicMaterial({
      color: 0xfff6d8,
      transparent: true,
      opacity: 0.55,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      side: THREE.DoubleSide,
    }),
  );
  beamCore.position.y = beamHeight / 2;
  beamCore.raycast = () => {};
  beamPivot.add(beamCore);
  group.add(beamPivot);

  const beamLight = new THREE.SpotLight(0xffe2a8, 0, cell * 3.2, 0.28, 0.45, 1.2);
  beamLight.position.set(0, 4, cell * 0.28);
  beamLight.target.position.set(0, beamHeight, cell * 0.28);
  group.add(beamLight);
  group.add(beamLight.target);

  group.add(dottedOverlay(hall, 0xffd0dc, 110));

  group.userData = {
    kind: "casino",
    animated: true,
    sign,
    signGlow,
    beamPivot,
    beam,
    beamLight,
  };
  return group;
}

export function makeSelection(cell = DEFAULT_CELL) {
  const verts = diamondVerticesWorld(0, 0, cell);
  const pts = [
    verts[0].x, 0.6, verts[0].z,
    verts[1].x, 0.6, verts[1].z,
    verts[2].x, 0.6, verts[2].z,
    verts[3].x, 0.6, verts[3].z,
    verts[0].x, 0.6, verts[0].z,
  ];
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  const line = new THREE.Line(
    geo,
    new THREE.LineBasicMaterial({ color: 0xffe08a }),
  );
  line.raycast = () => {};
  line.visible = false;
  return line;
}

export function updateCasino(casino, t, lightsOn) {
  const data = casino.userData;
  if (!data?.animated) return;
  const flash = 0.35 + 0.9 * (0.5 + 0.5 * Math.sin(t * 7.2));
  data.sign.material.emissiveIntensity = lightsOn ? flash : 0.15;
  data.signGlow.intensity = lightsOn ? 1.4 * flash : 0;
  const swing = lightsOn ? 1 : 0.15;
  data.beamPivot.rotation.z = Math.sin(t * 1.35) * 0.22 * swing;
  data.beamPivot.rotation.x = Math.cos(t * 1.05) * 0.16 * swing;
  data.beam.material.opacity = lightsOn ? 0.28 + 0.16 * flash : 0.08;
  data.beamLight.intensity = lightsOn ? 2.2 : 0;
  data.beamLight.target.position.set(
    Math.sin(t * 1.35) * 18,
    220,
    casino.userData.beamPivot.position.z + Math.cos(t * 1.05) * 12,
  );
}
