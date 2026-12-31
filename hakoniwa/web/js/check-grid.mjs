/** Node check: lattice matches Python, cell height follows solar-farm tips. */

import {
  DEFAULT_CELL,
  OBLIQUE_Y_SCALE,
  SOLAR_FARM_LR_DISTANCE,
  SOLAR_FARM_LR_TO_BOTTOM,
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

const expected = (2 * SOLAR_FARM_LR_TO_BOTTOM) / SOLAR_FARM_LR_DISTANCE;
assert(DEFAULT_CELL === 120, "DEFAULT_CELL");
assert(Math.abs(OBLIQUE_Y_SCALE - expected) < 1e-12, "OBLIQUE_Y_SCALE");

const { w, h } = cellScreenSize(120);
assert(w === 120, "width");
assert(Math.abs(h - 120 * expected) < 1e-9, "height from solar-farm tips");
assert(Math.abs(h - 2 * SOLAR_FARM_LR_TO_BOTTOM * (120 / SOLAR_FARM_LR_DISTANCE)) < 1e-9, "height is twice aligned half");

const n = diamondVerticesScreen(0, 0, 120);
const width = n[1].x - n[3].x;
const height = n[2].y - n[0].y;
assert(Math.abs(height / width - expected) < 1e-9, `ratio ${height / width}`);
assert(Math.abs(height - width * expected) < 1e-9, "height matches y scale");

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
assert(island.solarFarm, "solar farm placed");
assert(
  island.cells[island.solarFarm.i][island.solarFarm.j].building === "solar_farm",
  "solar farm cell",
);
assert(island.monster, "monster placed");

console.log("check-grid ok", { width, height, ratio: height / width });
