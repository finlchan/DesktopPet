/** Hakoniwa web v1: solar-farm cell height, pan/zoom, cell pick, animated casino. */

import * as THREE from "three/webgpu";
import {
  DEFAULT_CELL,
  GRID_SIZE,
  MAX_CELL,
  MIN_CELL,
  OBLIQUE_Y_SCALE,
  ZOOM_STEP,
  cellCenterWorld,
  diamondVerticesWorld,
  hitTest,
  mapBoundsScreen,
} from "./grid.js";
import { BUILDINGS, MONSTERS, TERRAIN, cellInfo, landCount, makeDemoIsland } from "./island.js";
import {
  MAX_ANIMATED_LIGHTS,
  loadTerrainTextures,
  makeCasino,
  makeColorBlock,
  makeDiamondGeometry,
  makeMonsterMesh,
  makeSelection,
  makeTerrainMesh,
  updateCasino,
} from "./meshes.js";

let canvas = document.getElementById("view");
const spriteCanvas = document.getElementById("sprites");
const statusEl = document.getElementById("status");
const cellInfoEl = document.getElementById("cell-info");
const iconBarEl = document.getElementById("icon-bar");
const panelEl = document.getElementById("panel");
const backendEl = document.getElementById("backend");
const bootErrorEl = document.getElementById("boot-error");

const ICONS = [
  { key: "notify", tip: "通知：歷史記錄框／警報／方格資訊", src: "../assets/icons/notify.png" },
  { key: "build", tip: "建築圖鑑", src: "../assets/icons/build.png" },
  { key: "info", tip: "本島基本資料", src: "../assets/icons/info.png" },
  { key: "guestbook", tip: "訪客留言板", src: "../assets/icons/guestbook.png" },
  { key: "settings", tip: "設定", src: "../assets/icons/settings.png" },
];

const PANEL_COPY = {
  notify: "通知：第一版只保留入口。歷史記錄、警報、方格資訊開關之後再接。",
  build: "建築圖鑑：第一版地圖上已有賭場與農場色塊。圖鑑樹之後再接。",
  info: "本島基本資料：箱庭島 · 網頁畫面第一版。規則與每小時結算仍走舊 EXE。",
  guestbook: "訪客留言板：預設關閉。第一版只保留入口。",
  settings: "設定：本機瀏覽器開啟，不依賴 NAS。伺服器連線之後再接。",
};

const island = makeDemoIsland();
const params = new URLSearchParams(location.search);
const forceWebGL = params.get("webgl") === "1";

const state = {
  cell: DEFAULT_CELL,
  panX: 0,
  panY: 0,
  selected: null,
  dragging: false,
  lastX: 0,
  lastY: 0,
  moved: false,
  icon: null,
  cellInfoOpen: true,
};

let renderer;
let camera;
let scene;
let casino;
let selection;
let origin = { x: 0, y: 0 };
let solarArt = null;
const timer = new THREE.Timer();

function formatDigits(value) {
  const raw = String(Math.max(0, Math.floor(Number(value) || 0)));
  const parts = [];
  const chars = raw.split("");
  chars.forEach((ch, idx) => {
    const fromEnd = chars.length - idx;
    parts.push(`<span class="digit">${ch}</span>`);
    if (fromEnd > 1 && fromEnd % 3 === 1) parts.push(`<span class="comma">,</span>`);
  });
  return `<span class="digits">${parts.join("")}</span>`;
}

function renderStatus() {
  const cells = landCount(island);
  statusEl.innerHTML = [
    `<div class="stat"><span class="label">狀態</span><span class="text">${island.status}</span></div>`,
    `<div class="stat"><span class="label">資金</span>${formatDigits(island.funds)}</div>`,
    `<div class="stat"><span class="label">糧食</span>${formatDigits(island.food)}</div>`,
    `<div class="stat"><span class="label">人口</span>${formatDigits(island.population)}</div>`,
    `<div class="stat"><span class="label">回合</span>${formatDigits(island.turn)}</div>`,
    `<div class="stat"><span class="label">格數</span>${formatDigits(cells)}</div>`,
    `<div class="stat"><span class="label">分數</span>${formatDigits(island.score)}</div>`,
  ].join("");
}

function renderIcons() {
  iconBarEl.innerHTML = "";
  for (const icon of ICONS) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "icon-btn";
    btn.title = icon.tip;
    btn.dataset.key = icon.key;
    btn.innerHTML = `<img src="${icon.src}" alt="${icon.tip}" />`;
    btn.addEventListener("click", () => toggleIcon(icon.key));
    iconBarEl.appendChild(btn);
  }
}

function toggleIcon(key) {
  state.icon = state.icon === key ? null : key;
  for (const btn of iconBarEl.querySelectorAll(".icon-btn")) {
    btn.classList.toggle("on", btn.dataset.key === state.icon);
  }
  if (!state.icon) {
    panelEl.hidden = true;
    return;
  }
  if (state.icon === "notify") {
    state.cellInfoOpen = !state.cellInfoOpen;
    if (!state.selected) cellInfoEl.hidden = !state.cellInfoOpen;
  }
  panelEl.hidden = false;
  panelEl.textContent = PANEL_COPY[state.icon];
}

function showCellInfo(i, j) {
  if (!state.cellInfoOpen) {
    cellInfoEl.hidden = true;
    return;
  }
  const info = cellInfo(island, i, j);
  cellInfoEl.hidden = false;
  cellInfoEl.innerHTML = `格 (${info.i}, ${info.j})<br>地形 ${info.terrain}<br>建築 ${info.building}<br>怪獸 ${info.monster}`;
}

function fitOrigin() {
  const bounds = mapBoundsScreen(GRID_SIZE, state.cell, 8);
  const mapW = bounds.maxX - bounds.minX;
  const mapH = bounds.maxY - bounds.minY;
  origin = {
    x: (canvas.clientWidth - mapW) / 2 - bounds.minX + state.panX,
    y: (canvas.clientHeight - mapH) / 2 - bounds.minY + state.panY,
  };
}

function worldFromCell(i, j) {
  return cellCenterWorld(i, j, DEFAULT_CELL);
}

function applyCamera() {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  camera.left = -w / 2;
  camera.right = w / 2;
  camera.top = h / 2;
  camera.bottom = -h / 2;
  camera.updateProjectionMatrix();

  const elev = Math.asin(Math.min(1, Math.max(-1, OBLIQUE_Y_SCALE)));
  const dist = Math.max(w, h) * 1.8;
  // Screen: +X right, +Y down. World: +X right, +Z south (screen down).
  // Lattice (0,0) should land on screen (origin.x, origin.y).
  const target = new THREE.Vector3(w / 2 - origin.x, 0, h / 2 - origin.y);
  // Looking straight down (H/W = 1) makes camera.up (0,1,0) parallel to the
  // view axis, so use world −Z as screen-up.
  if (elev >= Math.PI / 2 - 1e-6) {
    camera.up.set(0, 0, -1);
  } else {
    camera.up.set(0, 1, 0);
  }
  camera.position.set(
    target.x,
    target.y + dist * Math.sin(elev),
    target.z + dist * Math.cos(elev),
  );
  camera.lookAt(target);
  camera.updateMatrixWorld();
}

function screenOfWorld(x, y, z) {
  const s = scene ? scene.scale.x : 1;
  const v = new THREE.Vector3(x * s, y * s, z * s).project(camera);
  return {
    x: (v.x * 0.5 + 0.5) * canvas.clientWidth,
    y: (-v.y * 0.5 + 0.5) * canvas.clientHeight,
  };
}

function measureDiamond(i = island.casino.i, j = island.casino.j) {
  const c = worldFromCell(i, j);
  const verts = diamondVerticesWorld(c.x, c.z, DEFAULT_CELL);
  const n = screenOfWorld(verts[0].x, verts[0].y, verts[0].z);
  const e = screenOfWorld(verts[1].x, verts[1].y, verts[1].z);
  const s = screenOfWorld(verts[2].x, verts[2].y, verts[2].z);
  const w = screenOfWorld(verts[3].x, verts[3].y, verts[3].z);
  const width = Math.hypot(e.x - w.x, e.y - w.y);
  const height = Math.hypot(s.x - n.x, s.y - n.y);
  return {
    i,
    j,
    width,
    height,
    ratio: height / width,
    expected: OBLIQUE_Y_SCALE,
    cell: state.cell,
    backend: renderer?.backend?.isWebGPUBackend ? "webgpu" : "webgl",
  };
}

function pickAt(clientX, clientY) {
  const rect = canvas.getBoundingClientRect();
  const px = clientX - rect.left;
  const py = clientY - rect.top;
  // Convert projected diamond pick: rebuild screen centers from camera.
  let best = null;
  const order = [];
  for (let i = 0; i < GRID_SIZE; i += 1) {
    for (let j = 0; j < GRID_SIZE; j += 1) {
      const c = worldFromCell(i, j);
      const scr = screenOfWorld(c.x, 0, c.z);
      order.push({ i, j, x: scr.x, y: scr.y });
    }
  }
  order.sort((a, b) => a.y - b.y || a.x - b.x);
  for (let k = order.length - 1; k >= 0; k -= 1) {
    const cell = order[k];
    const dx = Math.abs(px - cell.x) / (state.cell / 2);
    const dy = Math.abs(py - cell.y) / ((state.cell * OBLIQUE_Y_SCALE) / 2);
    if (dx + dy <= 1 + 1e-6) {
      best = { i: cell.i, j: cell.j };
      break;
    }
  }
  return best;
}

function selectCell(hit) {
  state.selected = hit;
  if (!hit) {
    selection.visible = false;
    cellInfoEl.hidden = true;
    return;
  }
  const c = worldFromCell(hit.i, hit.j);
  selection.position.set(c.x, 0, c.z);
  selection.visible = true;
  showCellInfo(hit.i, hit.j);
}

function placeOnCell(object, i, j) {
  const c = cellCenterWorld(i, j, DEFAULT_CELL);
  object.position.set(c.x, 0, c.z);
}

async function webgpuCanPresent() {
  if (!navigator.gpu) return false;
  let device;
  try {
    const adapter = await navigator.gpu.requestAdapter();
    if (!adapter) return false;
    device = await adapter.requestDevice();
    const probe = document.createElement("canvas");
    probe.width = 8;
    probe.height = 8;
    const ctx = probe.getContext("webgpu");
    if (!ctx) return false;
    ctx.configure({
      device,
      format: navigator.gpu.getPreferredCanvasFormat(),
      alphaMode: "premultiplied",
    });
    const texture = ctx.getCurrentTexture();
    const encoder = device.createCommandEncoder();
    const pass = encoder.beginRenderPass({
      colorAttachments: [
        {
          view: texture.createView(),
          loadOp: "clear",
          storeOp: "store",
          clearValue: { r: 0.1, g: 0.2, b: 0.3, a: 1 },
        },
      ],
    });
    pass.end();
    device.queue.submit([encoder.finish()]);
    await device.queue.onSubmittedWorkDone();
    return true;
  } catch (err) {
    console.warn("WebGPU present probe failed, using WebGL fallback", err);
    return false;
  } finally {
    try {
      device?.destroy();
    } catch {
      /* ignore */
    }
  }
}

async function createRenderer() {
  const wantWebGL = forceWebGL || !(await webgpuCanPresent());
  renderer = new THREE.WebGPURenderer({
    canvas,
    antialias: true,
    alpha: true,
    forceWebGL: wantWebGL,
  });
  await renderer.init();
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
  renderer.setClearColor(0x000000, 0);
}

async function boot() {
  await createRenderer();

  const backend = renderer.backend?.isWebGPUBackend ? "WebGPU" : "WebGL";
  backendEl.textContent = `${backend} · 太陽能農場格高 · 格寬 ${DEFAULT_CELL}`;

  scene = new THREE.Scene();
  camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 8000);

  scene.add(new THREE.HemisphereLight(0xcfe8ff, 0x3a2a18, 0.95));
  const sun = new THREE.DirectionalLight(0xfff2d8, 1.05);
  sun.position.set(-80, 160, 90);
  scene.add(sun);

  const loader = new THREE.TextureLoader();
  const textures = await loadTerrainTextures(loader);
  const diamond = makeDiamondGeometry(DEFAULT_CELL);

  for (let i = 0; i < island.size; i += 1) {
    for (let j = 0; j < island.size; j += 1) {
      const cell = island.cells[i][j];
      const terrain = TERRAIN[cell.terrain];
      const mesh = makeTerrainMesh(
        diamond,
        textures[cell.terrain],
        new THREE.Color(
          terrain.color[0] / 255,
          terrain.color[1] / 255,
          terrain.color[2] / 255,
        ),
      );
      placeOnCell(mesh, i, j);
      scene.add(mesh);

      if (cell.building === "casino") {
        casino = makeCasino(DEFAULT_CELL);
        placeOnCell(casino, i, j);
        scene.add(casino);
      } else if (cell.building === "solar_farm") {
        // Drawn on the 2D overlay so ground tips can match the projected cell.
      } else if (cell.building) {
        const block = makeColorBlock(BUILDINGS[cell.building].color, DEFAULT_CELL);
        placeOnCell(block, i, j);
        scene.add(block);
      }
    }
  }

  if (island.monster) {
    const monster = makeMonsterMesh(MONSTERS[island.monster.kind].color, DEFAULT_CELL);
    placeOnCell(monster, island.monster.i, island.monster.j);
    scene.add(monster);
  }

  selection = makeSelection(DEFAULT_CELL);
  scene.add(selection);

  solarArt = await loadSolarFarmArt();
  fitOrigin();
  applyCamera();
  renderStatus();
  renderIcons();
  drawSolarFarms();

  window.__hakoniwa = {
    measureDiamond,
    pickAt,
    selectCell: (i, j) => selectCell({ i, j }),
    island,
    state,
    solarTips: () => solarArt?.tips || null,
    measureSolarFarm: () => measureSolarFarm(),
    hitTestScreen: (px, py) => hitTest(px, py, GRID_SIZE, state.cell, origin),
    screenCenter: (i, j) => {
      const c = worldFromCell(i, j);
      return screenOfWorld(c.x, 0, c.z);
    },
    maxAnimatedLights: MAX_ANIMATED_LIGHTS,
  };

  renderer.render(scene, camera);
  if (renderer.backend?.isWebGPUBackend && !(await canvasHasPaint())) {
    const url = new URL(location.href);
    url.searchParams.set("webgl", "1");
    location.replace(url.toString());
    return;
  }

  renderer.setAnimationLoop(() => {
    timer.update();
    const t = timer.getElapsed();
    if (casino) updateCasino(casino, t, MAX_ANIMATED_LIGHTS > 0);
    renderer.render(scene, camera);
    drawSolarFarms();
  });
}

async function canvasHasPaint() {
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  try {
    const bitmap = await createImageBitmap(canvas);
    const probe = document.createElement("canvas");
    probe.width = 48;
    probe.height = 48;
    const ctx = probe.getContext("2d");
    const sx = Math.max(0, (canvas.width - 48) / 2);
    const sy = Math.max(0, (canvas.height - 48) / 2);
    ctx.drawImage(bitmap, sx, sy, 48, 48, 0, 0, 48, 48);
    bitmap.close();
    const data = ctx.getImageData(0, 0, 48, 48).data;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] > 12 && data[i] + data[i + 1] + data[i + 2] > 24) return true;
    }
    return false;
  } catch {
    return false;
  }
}

function onResize() {
  if (!renderer) return;
  renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
  fitOrigin();
  applyCamera();
  drawSolarFarms();
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`無法載入 ${url}`));
    img.src = url;
  });
}

function measureArtTips(image) {
  const probe = document.createElement("canvas");
  probe.width = image.width;
  probe.height = image.height;
  const ctx = probe.getContext("2d");
  ctx.drawImage(image, 0, 0);
  const { data, width, height } = ctx.getImageData(0, 0, probe.width, probe.height);
  let minX = width;
  let minY = height;
  let maxX = -1;
  let maxY = -1;
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      if (data[(y * width + x) * 4 + 3] > 8) {
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
    }
  }
  const ysAt = (x) => {
    const ys = [];
    for (let y = 0; y < height; y += 1) {
      if (data[(y * width + x) * 4 + 3] > 8) ys.push(y);
    }
    return ys;
  };
  const leftYs = ysAt(minX);
  const rightYs = ysAt(maxX);
  const left = { x: minX, y: leftYs.reduce((a, b) => a + b, 0) / leftYs.length };
  const right = { x: maxX, y: rightYs.reduce((a, b) => a + b, 0) / rightYs.length };
  const bottomXs = [];
  for (let x = 0; x < width; x += 1) {
    if (data[(maxY * width + x) * 4 + 3] > 8) bottomXs.push(x);
  }
  const bottom = {
    x: bottomXs.reduce((a, b) => a + b, 0) / bottomXs.length,
    y: maxY,
  };
  return { left, right, bottom, width, height };
}

async function loadSolarFarmArt() {
  const image = await loadImage("./assets/solar_farm.png");
  return { image, tips: measureArtTips(image) };
}

function resizeSpriteCanvas() {
  if (!spriteCanvas) return null;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  if (spriteCanvas.width !== Math.round(w * dpr) || spriteCanvas.height !== Math.round(h * dpr)) {
    spriteCanvas.width = Math.round(w * dpr);
    spriteCanvas.height = Math.round(h * dpr);
  }
  const ctx = spriteCanvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return ctx;
}

function solarPlacement(i, j) {
  if (!solarArt) return null;
  const c = worldFromCell(i, j);
  const verts = diamondVerticesWorld(c.x, c.z, DEFAULT_CELL);
  const east = screenOfWorld(verts[1].x, verts[1].y, verts[1].z);
  const south = screenOfWorld(verts[2].x, verts[2].y, verts[2].z);
  const west = screenOfWorld(verts[3].x, verts[3].y, verts[3].z);
  const cellW = Math.hypot(east.x - west.x, east.y - west.y);
  const tipSpan = Math.max(1, solarArt.tips.right.x - solarArt.tips.left.x);
  const scale = cellW / tipSpan;
  return {
    west,
    east,
    south,
    scale,
    dx: west.x - solarArt.tips.left.x * scale,
    dy: south.y - solarArt.tips.bottom.y * scale,
    dw: solarArt.image.width * scale,
    dh: solarArt.image.height * scale,
  };
}

function drawSolarFarms() {
  const ctx = resizeSpriteCanvas();
  if (!ctx || !solarArt) return;
  ctx.imageSmoothingEnabled = true;
  for (let i = 0; i < island.size; i += 1) {
    for (let j = 0; j < island.size; j += 1) {
      if (island.cells[i][j].building !== "solar_farm") continue;
      const place = solarPlacement(i, j);
      if (!place) continue;
      ctx.drawImage(solarArt.image, place.dx, place.dy, place.dw, place.dh);
    }
  }
}

function measureSolarFarm() {
  if (!island.solarFarm || !solarArt) return null;
  const place = solarPlacement(island.solarFarm.i, island.solarFarm.j);
  if (!place) return null;
  const left = {
    x: place.dx + solarArt.tips.left.x * place.scale,
    y: place.dy + solarArt.tips.left.y * place.scale,
  };
  const right = {
    x: place.dx + solarArt.tips.right.x * place.scale,
    y: place.dy + solarArt.tips.right.y * place.scale,
  };
  const bottom = {
    x: place.dx + solarArt.tips.bottom.x * place.scale,
    y: place.dy + solarArt.tips.bottom.y * place.scale,
  };
  return {
    cell: island.solarFarm,
    west: place.west,
    east: place.east,
    south: place.south,
    left,
    right,
    bottom,
    leftErr: Math.hypot(left.x - place.west.x, left.y - place.west.y),
    rightErr: Math.hypot(right.x - place.east.x, right.y - place.east.y),
    bottomErr: Math.hypot(bottom.x - place.south.x, bottom.y - place.south.y),
  };
}

function zoomAt(factor, clientX, clientY) {
  const old = state.cell;
  const next = Math.max(MIN_CELL, Math.min(MAX_CELL, old * factor));
  if (Math.abs(next - old) < 1e-6) return;
  const rect = canvas.getBoundingClientRect();
  const ax = clientX - rect.left;
  const ay = clientY - rect.top;
  const ratio = next / old;
  state.cell = next;
  state.panX = ax - ratio * (ax - state.panX) - (1 - ratio) * (canvas.clientWidth / 2);
  state.panY = ay - ratio * (ay - state.panY) - (1 - ratio) * (canvas.clientHeight / 2);
  // World cell size stays DEFAULT_CELL; zoom is camera/screen scale via CSS? 
  // Keep lattice in DEFAULT_CELL world units and scale the rendered canvas mapping
  // by changing orthographic zoom through a root scale on the scene.
  if (scene) scene.scale.setScalar(state.cell / DEFAULT_CELL);
  fitOrigin();
  applyCamera();
}

canvas.addEventListener("pointerdown", (ev) => {
  if (ev.button === 1 || ev.button === 2 || ev.button === 0) {
    state.dragging = ev.button !== 0;
    state.moved = false;
    state.lastX = ev.clientX;
    state.lastY = ev.clientY;
    canvas.setPointerCapture(ev.pointerId);
  }
});

canvas.addEventListener("pointermove", (ev) => {
  if (!state.dragging && ev.buttons === 0) return;
  const dx = ev.clientX - state.lastX;
  const dy = ev.clientY - state.lastY;
  if (Math.hypot(dx, dy) > 3) state.moved = true;
  if (ev.buttons === 2 || ev.buttons === 4 || (ev.buttons === 1 && state.dragging)) {
    state.dragging = true;
    state.panX += dx;
    state.panY += dy;
    state.lastX = ev.clientX;
    state.lastY = ev.clientY;
    fitOrigin();
    applyCamera();
  } else if (ev.buttons === 1 && state.moved) {
    state.dragging = true;
    state.panX += dx;
    state.panY += dy;
    state.lastX = ev.clientX;
    state.lastY = ev.clientY;
    fitOrigin();
    applyCamera();
  }
});

canvas.addEventListener("pointerup", (ev) => {
  if (ev.button === 0 && !state.moved) {
    selectCell(pickAt(ev.clientX, ev.clientY));
  }
  state.dragging = false;
  state.moved = false;
});

canvas.addEventListener("contextmenu", (ev) => ev.preventDefault());

canvas.addEventListener(
  "wheel",
  (ev) => {
    ev.preventDefault();
    const factor = ev.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP;
    zoomAt(factor, ev.clientX, ev.clientY);
  },
  { passive: false },
);

window.addEventListener("resize", onResize);

boot().catch((err) => {
  bootErrorEl.style.display = "block";
  bootErrorEl.textContent = `畫面啟動失敗：${err?.message || err}`;
  console.error(err);
});
