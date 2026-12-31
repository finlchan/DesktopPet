/** Node check: lattice matches Python, diamond H/W uses 0.65 after Y squash. */

import {
  DEFAULT_CELL,
  OBLIQUE_Y_SCALE,
  cellCenterScreen,
  cellCenterWorld,
  cellScreenSize,
  diamondVerticesScreen,
  hitTest,
} from "./grid.js";
import { makeDemoIsland } from "./island.js";

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

assert(DEFAULT_CELL === 120, "DEFAULT_CELL");
assert(OBLIQUE_Y_SCALE === 0.65, "OBLIQUE_Y_SCALE");

const { w, h } = cellScreenSize(120);
assert(w === 120, "width");
assert(Math.abs(h - 78) < 1e-9, "height 0.65*120");

const n = diamondVerticesScreen(0, 0, 120);
const width = n[1].x - n[3].x;
const height = n[2].y - n[0].y;
assert(Math.abs(height / width - 0.65) < 1e-9, `ratio ${height / width}`);
assert(width > height, "wider than tall");
assert(Math.abs(height / width - 1) > 0.2, "not equal-diagonal");

const c00 = cellCenterScreen(0, 0, 120);
assert(c00.x === 0 && c00.y === 0, "origin cell");
const c10 = cellCenterScreen(1, 0, 120);
assert(Math.abs(c10.x - 90) < 1e-9, `odd stagger x ${c10.x}`);

const w00 = cellCenterWorld(0, 0, 120);
const w10 = cellCenterWorld(1, 0, 120);
assert(Math.abs(w10.x - w00.x - 90) < 1e-9, "world odd stagger");

const hit = hitTest(0, 0, 20, 120, { x: 0, y: 0 });
assert(hit && hit.i === 0 && hit.j === 0, "hit origin");

const island = makeDemoIsland();
assert(island.cells[island.casino.i][island.casino.j].building === "casino", "casino placed");
assert(island.monster, "monster placed");

console.log("check-grid ok", { width, height, ratio: height / width });
