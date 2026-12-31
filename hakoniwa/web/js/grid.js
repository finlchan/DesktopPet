/** 箱庭 lattice — same constants as hakoniwa/grid.py. Cell height from solar-farm tips. */

export const GRID_SIZE = 20;
export const DEFAULT_CELL = 120;
export const SOLAR_FARM_LR_DISTANCE = 317.0141952657641;
export const SOLAR_FARM_LR_TO_BOTTOM = 96.99092488342137;
export const OBLIQUE_Y_SCALE = (2 * SOLAR_FARM_LR_TO_BOTTOM) / SOLAR_FARM_LR_DISTANCE;
export const MIN_CELL = 12;
export const MAX_CELL = 256;
export const ZOOM_STEP = 1.12;

export function cellScreenSize(cell = DEFAULT_CELL) {
  const w = Number(cell);
  return { w, h: w * OBLIQUE_Y_SCALE };
}

/** Screen-space center before origin offset. Matches grid.cell_center. */
export function cellCenterScreen(i, j, cell = DEFAULT_CELL) {
  const { w, h } = cellScreenSize(cell);
  const ux = w / 2;
  const uy = h / 2;
  const vx = w / 2;
  const vy = -h / 2;
  let x = i * ux + j * vx;
  let y = i * uy + j * vy;
  if (i % 2 === 1) {
    x += vx / 2;
    y += vy / 2;
  }
  return { x, y };
}

/**
 * World XZ center. Logical 1:1 diamond on the ground:
 * i steps down-right, j steps up-right, odd i shifts +½ along v.
 * Camera elevation asin(OBLIQUE_Y_SCALE) then yields the solar-farm cell height.
 */
export function cellCenterWorld(i, j, cell = DEFAULT_CELL) {
  const half = Number(cell) / 2;
  let x = i * half + j * half;
  let z = i * half + j * -half;
  if (i % 2 === 1) {
    x += half / 2;
    z += -half / 2;
  }
  return { x, z };
}

export function diamondVerticesScreen(cx, cy, cell = DEFAULT_CELL) {
  const { w, h } = cellScreenSize(cell);
  const hw = w / 2;
  const hh = h / 2;
  return [
    { x: cx, y: cy - hh },
    { x: cx + hw, y: cy },
    { x: cx, y: cy + hh },
    { x: cx - hw, y: cy },
  ];
}

export function diamondVerticesWorld(cx, cz, cell = DEFAULT_CELL) {
  const hw = Number(cell) / 2;
  return [
    { x: cx, y: 0, z: cz - hw },
    { x: cx + hw, y: 0, z: cz },
    { x: cx, y: 0, z: cz + hw },
    { x: cx - hw, y: 0, z: cz },
  ];
}

export function pointInDiamond(px, py, cx, cy, cell = DEFAULT_CELL) {
  const { w, h } = cellScreenSize(cell);
  const dx = Math.abs(px - cx) / (w / 2);
  const dy = Math.abs(py - cy) / (h / 2);
  return dx + dy <= 1 + 1e-9;
}

export function paintOrder(size = GRID_SIZE, cell = DEFAULT_CELL) {
  const cells = [];
  for (let i = 0; i < size; i += 1) {
    for (let j = 0; j < size; j += 1) {
      const c = cellCenterScreen(i, j, cell);
      cells.push({ y: c.y, x: c.x, i, j });
    }
  }
  cells.sort((a, b) => a.y - b.y || a.x - b.x);
  return cells.map(({ i, j }) => [i, j]);
}

export function hitTest(px, py, size = GRID_SIZE, cell = DEFAULT_CELL, origin = { x: 0, y: 0 }) {
  const order = paintOrder(size, cell);
  for (let k = order.length - 1; k >= 0; k -= 1) {
    const [i, j] = order[k];
    const c = cellCenterScreen(i, j, cell);
    if (pointInDiamond(px, py, c.x + origin.x, c.y + origin.y, cell)) {
      return { i, j };
    }
  }
  return null;
}

export function neighbors(i, j, size = GRID_SIZE) {
  const deltas =
    i % 2 === 0
      ? [
          [0, -1],
          [0, 1],
          [-1, 0],
          [-1, -1],
          [1, 0],
          [1, -1],
        ]
      : [
          [0, -1],
          [0, 1],
          [-1, 0],
          [-1, 1],
          [1, 0],
          [1, 1],
        ];
  const out = [];
  for (const [di, dj] of deltas) {
    const ni = i + di;
    const nj = j + dj;
    if (ni >= 0 && nj >= 0 && ni < size && nj < size) out.push([ni, nj]);
  }
  return out;
}

export function centerCluster(size = GRID_SIZE) {
  const ci = Math.floor(size / 2) - 1;
  const cj = Math.floor(size / 2) - 1;
  const cells = [[ci, cj], ...neighbors(ci, cj, size)];
  const seen = new Set();
  const unique = [];
  for (const [i, j] of cells) {
    const key = `${i},${j}`;
    if (seen.has(key)) continue;
    seen.add(key);
    unique.push([i, j]);
  }
  return unique;
}

export function mapBoundsScreen(size = GRID_SIZE, cell = DEFAULT_CELL, pad = 8) {
  const { w, h } = cellScreenSize(cell);
  const hw = w / 2;
  const hh = h / 2;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (let i = 0; i < size; i += 1) {
    for (let j = 0; j < size; j += 1) {
      const c = cellCenterScreen(i, j, cell);
      minX = Math.min(minX, c.x - hw);
      maxX = Math.max(maxX, c.x + hw);
      minY = Math.min(minY, c.y - hh);
      maxY = Math.max(maxY, c.y + hh);
    }
  }
  return { minX: minX - pad, minY: minY - pad, maxX: maxX + pad, maxY: maxY + pad };
}
