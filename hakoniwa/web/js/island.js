/** Demo island for the web v1 view. Rules stay in the existing EXE. */

import { GRID_SIZE, centerCluster, neighbors } from "./grid.js";

export const TERRAIN = {
  sea: { label: "海", color: [28, 72, 140], land: false, tile: "sea-01.png" },
  shallow: { label: "淺灘", color: [72, 168, 176], land: false, tile: "shallow-01.png" },
  dirt: { label: "荒地", color: [139, 90, 43], land: true, tile: "dirt-01.png" },
  grass: { label: "平地", color: [74, 143, 60], land: true, tile: "grass-01.png" },
};

export const BUILDINGS = {
  farm: { label: "農場", color: [210, 190, 60] },
  casino: { label: "賭場", color: [168, 72, 96] },
  solar_farm: { label: "太陽能農場", color: [196, 186, 74] },
};

export const MONSTERS = {
  inora: { label: "伊諾拉", color: [70, 200, 90] },
};

function key(i, j) {
  return `${i},${j}`;
}

export function makeDemoIsland() {
  const size = GRID_SIZE;
  const cells = [];
  for (let i = 0; i < size; i += 1) {
    const row = [];
    for (let j = 0; j < size; j += 1) {
      row.push({ terrain: "sea", building: null });
    }
    cells.push(row);
  }

  const land = centerCluster(size);
  const landSet = new Set(land.map(([i, j]) => key(i, j)));
  land.forEach(([i, j], idx) => {
    cells[i][j] = { terrain: idx % 2 === 0 ? "dirt" : "grass", building: null };
  });
  for (const [i, j] of land) {
    for (const [ni, nj] of neighbors(i, j, size)) {
      if (!landSet.has(key(ni, nj)) && cells[ni][nj].terrain === "sea") {
        cells[ni][nj] = { terrain: "shallow", building: null };
      }
    }
  }

  const grass = land.find(([i, j]) => cells[i][j].terrain === "grass") || land[1];
  const dirt = land.find(([i, j]) => cells[i][j].terrain === "dirt") || land[0];
  const monsterCell =
    land.find(
      ([i, j]) =>
        (i !== grass[0] || j !== grass[1]) && (i !== dirt[0] || j !== dirt[1]),
    ) || land[2];
  const solarCell =
    land.find(
      ([i, j]) =>
        (i !== grass[0] || j !== grass[1]) &&
        (i !== dirt[0] || j !== dirt[1]) &&
        (i !== monsterCell[0] || j !== monsterCell[1]),
    ) || land[3];

  cells[grass[0]][grass[1]].building = "casino";
  cells[dirt[0]][dirt[1]].building = "farm";
  cells[solarCell[0]][solarCell[1]].building = "solar_farm";

  return {
    size,
    name: "箱庭島",
    status: "本機網頁",
    funds: 1000,
    food: 500,
    population: 100,
    turn: 1,
    score: 0,
    cells,
    casino: { i: grass[0], j: grass[1] },
    farm: { i: dirt[0], j: dirt[1] },
    solarFarm: { i: solarCell[0], j: solarCell[1] },
    monster: { kind: "inora", i: monsterCell[0], j: monsterCell[1] },
  };
}

export function landCount(island) {
  let n = 0;
  for (const row of island.cells) {
    for (const cell of row) {
      if (TERRAIN[cell.terrain]?.land) n += 1;
    }
  }
  return n;
}

export function cellInfo(island, i, j) {
  const cell = island.cells[i][j];
  const terrain = TERRAIN[cell.terrain];
  const building = cell.building ? BUILDINGS[cell.building] : null;
  const monster =
    island.monster && island.monster.i === i && island.monster.j === j
      ? MONSTERS[island.monster.kind]
      : null;
  return {
    i,
    j,
    terrain: terrain?.label || cell.terrain,
    building: building?.label || "（無）",
    monster: monster?.label || "（無）",
  };
}
