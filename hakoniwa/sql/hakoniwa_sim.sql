-- hakoniwa/sql/hakoniwa_sim.sql
-- Idle 箱庭島 turn source of truth.
-- The game loads this script into SQLite (memory) and reads only these
-- tables for the autonomous step: policies, policy_effects,
-- policy_exclusions, axis_bonuses, policy_bonuses, buildings,
-- spawn_rules, disasters, disaster_effects, disaster_mods,
-- disaster_mitigations, sim_constants.
-- A turn applies the one primary policy and the one secondary policy.
-- It does not apply the other 98 rows.
-- Secondary amounts use sim_constants.secondary_percent (integer).
-- Island sim_seed + turn keep the rolls replayable.

PRAGMA foreign_keys = ON;

CREATE TABLE axes (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  sort INTEGER NOT NULL
);

CREATE TABLE policies (
  id TEXT PRIMARY KEY,
  axis_id TEXT NOT NULL REFERENCES axes(id),
  label TEXT NOT NULL,
  sort INTEGER NOT NULL
);

CREATE TABLE policy_effects (
  policy_id TEXT NOT NULL REFERENCES policies(id),
  stat TEXT NOT NULL,
  amount INTEGER NOT NULL,
  PRIMARY KEY (policy_id, stat)
);

CREATE TABLE policy_exclusions (
  policy_a TEXT NOT NULL REFERENCES policies(id),
  policy_b TEXT NOT NULL REFERENCES policies(id),
  reason TEXT NOT NULL,
  PRIMARY KEY (policy_a, policy_b)
);

CREATE TABLE axis_bonuses (
  axis_a TEXT NOT NULL REFERENCES axes(id),
  axis_b TEXT NOT NULL REFERENCES axes(id),
  stat TEXT NOT NULL,
  amount INTEGER NOT NULL
);

CREATE TABLE policy_bonuses (
  policy_a TEXT NOT NULL REFERENCES policies(id),
  policy_b TEXT NOT NULL REFERENCES policies(id),
  stat TEXT NOT NULL,
  amount INTEGER NOT NULL
);

CREATE TABLE buildings (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  category TEXT NOT NULL,
  blurb TEXT NOT NULL,
  auto_pool INTEGER NOT NULL,
  -- 每回合的被動產出與島分數。0 表示沿用程式內原有權重（舊建築不受影響），
  -- 晚期建築靠這兩欄才有實際作用。
  funds_per_turn INTEGER NOT NULL DEFAULT 0,
  food_per_turn INTEGER NOT NULL DEFAULT 0,
  score INTEGER NOT NULL DEFAULT 0,
  -- 每回合的維持費（資金）。晚期設施每回合吃掉一部分收入。
  upkeep_per_turn INTEGER NOT NULL DEFAULT 0,
  -- 方針自動蓋這座時要付的工程費。這是後期真正的資金出口：
  -- 越晚期的設施越貴，資金不會一直停在流動上限。
  build_cost INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE spawn_rules (
  id INTEGER PRIMARY KEY,
  building_id TEXT NOT NULL REFERENCES buildings(id),
  axis_id TEXT NOT NULL REFERENCES axes(id),
  weight INTEGER NOT NULL,
  chance_bp INTEGER NOT NULL,
  min_turn INTEGER NOT NULL,
  min_pop INTEGER NOT NULL,
  requires_building TEXT NOT NULL,
  max_count INTEGER NOT NULL,
  -- 後期解鎖：資金與陸地格數到門檻之後這條規則才成立。
  min_funds INTEGER NOT NULL DEFAULT 0,
  min_land INTEGER NOT NULL DEFAULT 0
);

-- 主軸蓋出來的建築會推動副軸：改副軸建築的生成權重，或改副軸的災害機率。
-- kind: 'spawn'（生成權重 +amount_bp）或 'disaster'（災害機率 +amount_bp）。
-- 只在「該建築屬於主方針的軸」且「target_axis 是副方針的軸」時生效。
CREATE TABLE building_axis_effects (
  id INTEGER PRIMARY KEY,
  building_id TEXT NOT NULL REFERENCES buildings(id),
  target_axis TEXT NOT NULL REFERENCES axes(id),
  kind TEXT NOT NULL,
  amount_bp INTEGER NOT NULL
);

CREATE TABLE disasters (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  chance_bp INTEGER NOT NULL,
  -- 災害隨島变大而加重：每格陸地加成 severity_bp_per_land（萬分比）。
  -- 7 格的小島幾乎不變，60 格的大島會明顯吃重，後期才不會變雜訊。
  severity_bp_per_land INTEGER NOT NULL DEFAULT 0,
  mark TEXT NOT NULL,
  mark_r INTEGER NOT NULL,
  mark_g INTEGER NOT NULL,
  mark_b INTEGER NOT NULL,
  mark_shape TEXT NOT NULL
);

CREATE TABLE disaster_effects (
  disaster_id TEXT NOT NULL REFERENCES disasters(id),
  stat TEXT NOT NULL,
  amount INTEGER NOT NULL
);

CREATE TABLE disaster_mods (
  disaster_id TEXT NOT NULL REFERENCES disasters(id),
  axis_id TEXT NOT NULL REFERENCES axes(id),
  chance_delta_bp INTEGER NOT NULL
);

-- 防災設施：島上有這座建築時，對得上的災害少扣資金或糧食。
-- reduce_amount 是正數，實際少扣的量不會超過這次災害原本要扣的量。
CREATE TABLE disaster_mitigations (
  id INTEGER PRIMARY KEY,
  building_id TEXT NOT NULL REFERENCES buildings(id),
  disaster_id TEXT NOT NULL REFERENCES disasters(id),
  stat TEXT NOT NULL,
  reduce_amount INTEGER NOT NULL
);

CREATE TABLE sim_constants (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

-- 怪獸踐踏的代價。每次踐踏都必須留下實質損失，但方針建築不會被拆掉。
-- target：facility（方針長出的建築）／plain（非方針建築）／land（空地或荒地）
--         ／monument（抗踩的紀念物）。
-- stat：funds／food 是量表損失（正數＝被吃掉多少）；
--       level 打掉一級設施等級；building 為負數時拆除非方針建築。
-- amount 是 7 格、且島上沒有其他建築時的基準量。
-- 損失同時隨「島的規模」（scale_bp_per_land，每多一格陸地）與「發展程度」
-- （scale_bp_per_building，每多一座設施）放大，後期才不會變成蚊子叮。
-- floor_abs 保證最小損失，cap_abs 讓一次踐踏不會把量表一次歸零。
CREATE TABLE monster_stomp_effects (
  id INTEGER PRIMARY KEY,
  target TEXT NOT NULL,
  stat TEXT NOT NULL,
  amount INTEGER NOT NULL,
  scale_bp_per_land INTEGER NOT NULL DEFAULT 0,
  scale_bp_per_building INTEGER NOT NULL DEFAULT 0,
  floor_abs INTEGER NOT NULL DEFAULT 1,
  cap_abs INTEGER NOT NULL DEFAULT 0,
  cap_share_bp INTEGER NOT NULL DEFAULT 10000,
  chance_bp INTEGER NOT NULL DEFAULT 10000
);

-- 怪獸種類。每一隻的行為都在這張表上：走動機率、滯留回合、色塊顏色與形狀，
-- 以及 monster_stomp_mods 裡的踐踏倍率。程式不認識任何一種怪獸的名字。
CREATE TABLE monsters (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  color_r INTEGER NOT NULL,
  color_g INTEGER NOT NULL,
  color_b INTEGER NOT NULL,
  glyph TEXT NOT NULL DEFAULT 'square',
  hp INTEGER NOT NULL DEFAULT 1,
  -- 每回合走到相鄰一格的機率（萬分比）。0 = 站著不動。
  move_bp INTEGER NOT NULL DEFAULT 7500,
  -- 滯留回合數：>0 時她待這麼多回合就走（0 = 一直留著）。
  dwell_turns INTEGER NOT NULL DEFAULT 0,
  spawn_weight INTEGER NOT NULL DEFAULT 1,
  min_turn INTEGER NOT NULL DEFAULT 3,
  min_pop INTEGER NOT NULL DEFAULT 150,
  blurb TEXT NOT NULL,
  -- 箱庭諸島2：有的種類一回合可能再走一格；奇數或偶數回合硬化擋飛彈。
  extra_step_bp INTEGER NOT NULL DEFAULT 0,
  harden_parity INTEGER NOT NULL DEFAULT -1
);

-- 每種怪獸對每種損失的倍率（10000 = 原樣，0 = 完全不碰）。
-- funds／food 乘在損失量上；level 乘在「掉一級」的機率上。
CREATE TABLE monster_stomp_mods (
  monster_id TEXT NOT NULL REFERENCES monsters(id),
  stat TEXT NOT NULL,
  scale_bp INTEGER NOT NULL,
  PRIMARY KEY (monster_id, stat)
);

-- 季節循環：每 hours 小時換一季，一輪剛好一週。food_bp／funds_bp 是
-- 每格陸地基本產出的倍率（10000＝不變），disaster_chance_bp 加減該季的
-- 每小時災害機率。
CREATE TABLE seasons (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  sort INTEGER NOT NULL,
  hours INTEGER NOT NULL,
  food_bp INTEGER NOT NULL DEFAULT 10000,
  funds_bp INTEGER NOT NULL DEFAULT 10000,
  disaster_chance_bp INTEGER NOT NULL DEFAULT 0,
  blurb TEXT NOT NULL
);

-- 季節讓某些災害更容易或更不容易抽到（權重加減，萬分比）。
CREATE TABLE season_disaster_mods (
  season_id TEXT NOT NULL REFERENCES seasons(id),
  disaster_id TEXT NOT NULL REFERENCES disasters(id),
  chance_delta_bp INTEGER NOT NULL,
  PRIMARY KEY (season_id, disaster_id)
);

INSERT INTO axes (id, label, sort) VALUES
  ('econ', '經濟', 1),
  ('mil', '軍事', 2),
  ('cul', '文化', 3),
  ('fai', '信仰', 4),
  ('sci', '科技', 5),
  ('pop', '人口', 6),
  ('trd', '貿易', 7),
  ('saf', '防災', 8),
  ('exp', '擴張', 9),
  ('wel', '福利', 10);

INSERT INTO policies (id, axis_id, label, sort) VALUES
  ('econ_01', 'econ', '自由港市', 1),
  ('econ_02', 'econ', '計劃配給', 2),
  ('econ_03', 'econ', '重工優先', 3),
  ('econ_04', 'econ', '農業本位', 4),
  ('econ_05', 'econ', '緊縮財政', 5),
  ('econ_06', 'econ', '公共投資', 6),
  ('econ_07', 'econ', '島內消費券', 7),
  ('econ_08', 'econ', '稅收改革', 8),
  ('econ_09', 'econ', '中小企業補助', 9),
  ('econ_10', 'econ', '國庫備蓄', 10),
  ('mil_01', 'mil', '徵兵制', 1),
  ('mil_02', 'mil', '職業軍隊', 2),
  ('mil_03', 'mil', '先發威嚇', 3),
  ('mil_04', 'mil', '專守防衛', 4),
  ('mil_05', 'mil', '海岸巡邏', 5),
  ('mil_06', 'mil', '飛彈整備', 6),
  ('mil_07', 'mil', '民防編組', 7),
  ('mil_08', 'mil', '裁軍紅利', 8),
  ('mil_09', 'mil', '軍港優先', 9),
  ('mil_10', 'mil', '紙糊嚇阻', 10),
  ('cul_01', 'cul', '傳統保存', 1),
  ('cul_02', 'cul', '前衛藝術季', 2),
  ('cul_03', 'cul', '觀光文創', 3),
  ('cul_04', 'cul', '博物館島', 4),
  ('cul_05', 'cul', '節慶曆', 5),
  ('cul_06', 'cul', '景觀保存', 6),
  ('cul_07', 'cul', '電影外景', 7),
  ('cul_08', 'cul', '地方語言', 8),
  ('cul_09', 'cul', '公共圖書館', 9),
  ('cul_10', 'cul', '紀念碑計畫', 10),
  ('fai_01', 'fai', '國教護持', 1),
  ('fai_02', 'fai', '政教分離', 2),
  ('fai_03', 'fai', '神社復興', 3),
  ('fai_04', 'fai', '祭典巡禮', 4),
  ('fai_05', 'fai', '靜修日', 5),
  ('fai_06', 'fai', '海神祭祀', 6),
  ('fai_07', 'fai', '山岳信仰', 7),
  ('fai_08', 'fai', '慈善托缽', 8),
  ('fai_09', 'fai', '世俗化', 9),
  ('fai_10', 'fai', '祈安法會', 10),
  ('sci_01', 'sci', '基礎研究', 1),
  ('sci_02', 'sci', '農業試驗', 2),
  ('sci_03', 'sci', '電力網', 3),
  ('sci_04', 'sci', '觀測衛星', 4),
  ('sci_05', 'sci', '大學擴招', 5),
  ('sci_06', 'sci', '研究所補助', 6),
  ('sci_07', 'sci', '自動化工場', 7),
  ('sci_08', 'sci', '養殖技術', 8),
  ('sci_09', 'sci', '防災科學', 9),
  ('sci_10', 'sci', '火箭觀測', 10),
  ('pop_01', 'pop', '開放移民', 1),
  ('pop_02', 'pop', '限制入境', 2),
  ('pop_03', 'pop', '出生獎勵', 3),
  ('pop_04', 'pop', '歸島計畫', 4),
  ('pop_05', 'pop', '新村拓點', 5),
  ('pop_06', 'pop', '都市集中', 6),
  ('pop_07', 'pop', '高齡安養', 7),
  ('pop_08', 'pop', '青年住宅', 8),
  ('pop_09', 'pop', '勞動簽證', 9),
  ('pop_10', 'pop', '人口普查', 10),
  ('trd_01', 'trd', '免稅貿易', 1),
  ('trd_02', 'trd', '保護關稅', 2),
  ('trd_03', 'trd', '糧食出口', 3),
  ('trd_04', 'trd', '糧食進口', 4),
  ('trd_05', 'trd', '港灣優先', 5),
  ('trd_06', 'trd', '造船補貼', 6),
  ('trd_07', 'trd', '觀光包船', 7),
  ('trd_08', 'trd', '島際協定', 8),
  ('trd_09', 'trd', '戰略物資', 9),
  ('trd_10', 'trd', '公平貿易', 10),
  ('saf_01', 'saf', '全面海防', 1),
  ('saf_02', 'saf', '疏散優先', 2),
  ('saf_03', 'saf', '防波堤網', 3),
  ('saf_04', 'saf', '消防編制', 4),
  ('saf_05', 'saf', '耐震補強', 5),
  ('saf_06', 'saf', '森林防火', 6),
  ('saf_07', 'saf', '備災倉庫', 7),
  ('saf_08', 'saf', '火山監測', 8),
  ('saf_09', 'saf', '海岸原貌', 9),
  ('saf_10', 'saf', '互助保險', 10),
  ('exp_01', 'exp', '填海造陸', 1),
  ('exp_02', 'exp', '造山開發', 2),
  ('exp_03', 'exp', '離島前進', 3),
  ('exp_04', 'exp', '平地整理', 4),
  ('exp_05', 'exp', '深海探勘', 5),
  ('exp_06', 'exp', '油田賭注', 6),
  ('exp_07', 'exp', '新市街', 7),
  ('exp_08', 'exp', '邊界哨站', 8),
  ('exp_09', 'exp', '景觀開發', 9),
  ('exp_10', 'exp', '保守經營', 10),
  ('wel_01', 'wel', '高福利', 1),
  ('wel_02', 'wel', '糧食配給', 2),
  ('wel_03', 'wel', '公共醫療', 3),
  ('wel_04', 'wel', '公園綠地', 4),
  ('wel_05', 'wel', '超市補貼', 5),
  ('wel_06', 'wel', '住宅津貼', 6),
  ('wel_07', 'wel', '失業救濟', 7),
  ('wel_08', 'wel', '兒童食堂', 8),
  ('wel_09', 'wel', '最低工資', 9),
  ('wel_10', 'wel', '節儉福利', 10);

INSERT INTO policy_effects (policy_id, stat, amount) VALUES
  ('econ_01', 'funds', 12),
  ('econ_01', 'people', 1),
  ('econ_02', 'food', 8),
  ('econ_02', 'funds', -4),
  ('econ_03', 'funds', 10),
  ('econ_03', 'food', -3),
  ('econ_03', 'military', 1),
  ('econ_04', 'food', 12),
  ('econ_04', 'funds', -2),
  ('econ_04', 'people', 1),
  ('econ_05', 'funds', 6),
  ('econ_05', 'people', -2),
  ('econ_06', 'funds', -4),
  ('econ_06', 'people', 3),
  ('econ_07', 'funds', -6),
  ('econ_07', 'food', 4),
  ('econ_07', 'people', 2),
  ('econ_08', 'funds', 8),
  ('econ_08', 'people', -1),
  ('econ_09', 'funds', -3),
  ('econ_09', 'people', 2),
  ('econ_10', 'funds', 4),
  ('econ_10', 'food', 4),
  ('mil_01', 'military', 8),
  ('mil_01', 'people', -2),
  ('mil_01', 'funds', -3),
  ('mil_02', 'military', 5),
  ('mil_02', 'funds', -6),
  ('mil_03', 'military', 6),
  ('mil_03', 'funds', -4),
  ('mil_04', 'military', 4),
  ('mil_04', 'funds', -2),
  ('mil_05', 'military', 3),
  ('mil_05', 'funds', -1),
  ('mil_06', 'military', 7),
  ('mil_06', 'funds', -8),
  ('mil_07', 'military', 3),
  ('mil_07', 'people', 1),
  ('mil_07', 'funds', -2),
  ('mil_08', 'military', -4),
  ('mil_08', 'funds', 8),
  ('mil_09', 'military', 4),
  ('mil_09', 'funds', -3),
  ('mil_10', 'military', 2),
  ('mil_10', 'funds', 1),
  ('cul_01', 'people', 2),
  ('cul_01', 'funds', -2),
  ('cul_02', 'people', 3),
  ('cul_02', 'funds', -4),
  ('cul_03', 'funds', 6),
  ('cul_03', 'people', 1),
  ('cul_04', 'funds', -3),
  ('cul_04', 'people', 2),
  ('cul_05', 'people', 2),
  ('cul_05', 'food', -1),
  ('cul_06', 'funds', -2),
  ('cul_06', 'people', 1),
  ('cul_07', 'funds', 5),
  ('cul_07', 'people', 1),
  ('cul_08', 'people', 1),
  ('cul_08', 'funds', -1),
  ('cul_09', 'people', 2),
  ('cul_09', 'funds', -3),
  ('cul_09', 'food', 1),
  ('cul_10', 'military', 1),
  ('cul_10', 'funds', -5),
  ('cul_10', 'people', 1),
  ('fai_01', 'people', 2),
  ('fai_01', 'military', 1),
  ('fai_01', 'funds', -2),
  ('fai_02', 'people', 1),
  ('fai_02', 'funds', 2),
  ('fai_03', 'people', 3),
  ('fai_03', 'funds', -3),
  ('fai_04', 'funds', 4),
  ('fai_04', 'people', 2),
  ('fai_05', 'food', 2),
  ('fai_05', 'people', 1),
  ('fai_06', 'military', 1),
  ('fai_06', 'food', 2),
  ('fai_07', 'people', 1),
  ('fai_07', 'military', 1),
  ('fai_08', 'food', -2),
  ('fai_08', 'people', 3),
  ('fai_09', 'funds', 3),
  ('fai_09', 'people', -1),
  ('fai_10', 'military', 2),
  ('fai_10', 'funds', -2),
  ('sci_01', 'funds', -4),
  ('sci_01', 'military', 2),
  ('sci_02', 'food', 8),
  ('sci_02', 'funds', -3),
  ('sci_03', 'funds', 6),
  ('sci_03', 'people', 1),
  ('sci_04', 'military', 3),
  ('sci_04', 'funds', -6),
  ('sci_05', 'people', 3),
  ('sci_05', 'funds', -4),
  ('sci_06', 'funds', -5),
  ('sci_06', 'military', 2),
  ('sci_07', 'funds', 8),
  ('sci_07', 'people', -2),
  ('sci_08', 'food', 6),
  ('sci_08', 'funds', -2),
  ('sci_09', 'military', 1),
  ('sci_09', 'funds', -2),
  ('sci_10', 'funds', -8),
  ('sci_10', 'military', 4),
  ('pop_01', 'people', 8),
  ('pop_01', 'funds', 2),
  ('pop_01', 'food', -4),
  ('pop_02', 'people', -3),
  ('pop_02', 'funds', 1),
  ('pop_02', 'food', 3),
  ('pop_03', 'people', 5),
  ('pop_03', 'funds', -4),
  ('pop_04', 'people', 4),
  ('pop_04', 'funds', -2),
  ('pop_05', 'people', 3),
  ('pop_05', 'funds', -3),
  ('pop_06', 'people', 2),
  ('pop_06', 'funds', 3),
  ('pop_07', 'people', 1),
  ('pop_07', 'funds', -3),
  ('pop_07', 'food', 1),
  ('pop_08', 'people', 4),
  ('pop_08', 'funds', -5),
  ('pop_09', 'people', 3),
  ('pop_09', 'funds', 4),
  ('pop_09', 'food', -2),
  ('pop_10', 'people', 1),
  ('pop_10', 'funds', -1),
  ('trd_01', 'funds', 10),
  ('trd_01', 'food', -2),
  ('trd_02', 'funds', 4),
  ('trd_02', 'food', 2),
  ('trd_03', 'funds', 6),
  ('trd_03', 'food', -6),
  ('trd_04', 'food', 8),
  ('trd_04', 'funds', -6),
  ('trd_05', 'funds', 5),
  ('trd_05', 'military', 1),
  ('trd_06', 'funds', -4),
  ('trd_06', 'military', 2),
  ('trd_07', 'funds', 4),
  ('trd_07', 'people', 2),
  ('trd_08', 'funds', 3),
  ('trd_08', 'food', 2),
  ('trd_09', 'military', 3),
  ('trd_09', 'funds', -3),
  ('trd_10', 'people', 2),
  ('trd_10', 'funds', 2),
  ('saf_01', 'military', 3),
  ('saf_01', 'funds', -4),
  ('saf_02', 'people', 1),
  ('saf_02', 'funds', -2),
  ('saf_02', 'food', 1),
  ('saf_03', 'military', 2),
  ('saf_03', 'funds', -3),
  ('saf_04', 'funds', -2),
  ('saf_04', 'military', 1),
  ('saf_05', 'funds', -3),
  ('saf_05', 'people', 1),
  ('saf_06', 'funds', -1),
  ('saf_06', 'food', 1),
  ('saf_07', 'food', 6),
  ('saf_07', 'funds', -3),
  ('saf_08', 'funds', -2),
  ('saf_08', 'military', 1),
  ('saf_08', 'food', 2),
  ('saf_09', 'funds', -1),
  ('saf_09', 'people', 1),
  ('saf_10', 'funds', -2),
  ('saf_10', 'people', 2),
  ('exp_01', 'funds', -6),
  ('exp_01', 'people', 2),
  ('exp_02', 'funds', 3),
  ('exp_02', 'military', 1),
  ('exp_03', 'funds', -4),
  ('exp_03', 'people', 2),
  ('exp_04', 'funds', -2),
  ('exp_04', 'food', 2),
  ('exp_05', 'funds', 4),
  ('exp_05', 'military', 2),
  ('exp_06', 'funds', 8),
  ('exp_06', 'food', -1),
  ('exp_07', 'people', 3),
  ('exp_07', 'funds', -3),
  ('exp_08', 'military', 3),
  ('exp_08', 'funds', -2),
  ('exp_09', 'funds', 3),
  ('exp_09', 'people', 1),
  ('exp_10', 'funds', 2),
  ('exp_10', 'people', -1),
  ('wel_01', 'people', 4),
  ('wel_01', 'funds', -6),
  ('wel_01', 'food', 2),
  ('wel_02', 'food', 6),
  ('wel_02', 'people', -1),
  ('wel_03', 'people', 3),
  ('wel_03', 'funds', -4),
  ('wel_04', 'people', 2),
  ('wel_04', 'funds', -2),
  ('wel_05', 'food', 4),
  ('wel_05', 'funds', -3),
  ('wel_06', 'people', 3),
  ('wel_06', 'funds', -5),
  ('wel_07', 'people', 2),
  ('wel_07', 'funds', -5),
  ('wel_08', 'food', 3),
  ('wel_08', 'people', 2),
  ('wel_08', 'funds', -3),
  ('wel_09', 'funds', -3),
  ('wel_09', 'people', 2),
  ('wel_10', 'people', 1),
  ('wel_10', 'funds', -1),
  ('wel_10', 'food', 2);

INSERT INTO policy_exclusions (policy_a, policy_b, reason) VALUES
  ('econ_01', 'econ_02', '自由港與計劃配給不能並用'),
  ('econ_03', 'econ_04', '重工與農業本位互斥'),
  ('econ_05', 'econ_06', '緊縮與公共投資互斥'),
  ('econ_05', 'wel_01', '緊縮與高福利互斥'),
  ('mil_01', 'mil_08', '徵兵與裁軍互斥'),
  ('mil_03', 'mil_04', '先發威嚇與專守防衛互斥'),
  ('mil_06', 'mil_08', '飛彈整備與裁軍互斥'),
  ('cul_01', 'cul_02', '傳統保存與前衛藝術互斥'),
  ('fai_01', 'fai_02', '國教與政教分離互斥'),
  ('fai_01', 'fai_09', '國教與世俗化互斥'),
  ('pop_01', 'pop_02', '開放移民與限制入境互斥'),
  ('trd_01', 'trd_02', '免稅貿易與保護關稅互斥'),
  ('trd_03', 'trd_04', '糧食出口與進口互斥'),
  ('trd_03', 'wel_02', '糧食出口與配給互斥'),
  ('saf_01', 'saf_09', '全面海防與海岸原貌互斥'),
  ('exp_01', 'saf_09', '填海造陸與海岸原貌互斥'),
  ('exp_02', 'cul_06', '造山開發與景觀保存互斥'),
  ('exp_01', 'exp_10', '填海與保守經營互斥'),
  ('sci_07', 'wel_09', '自動化裁員與最低工資互斥'),
  ('pop_06', 'exp_03', '都市集中與離島前進互斥');

INSERT INTO axis_bonuses (axis_a, axis_b, stat, amount) VALUES
  ('econ', 'trd', 'funds', 6),
  ('econ', 'sci', 'funds', 4),
  ('mil', 'saf', 'military', 4),
  ('pop', 'wel', 'people', 4),
  ('pop', 'wel', 'food', -2),
  ('cul', 'fai', 'people', 2),
  ('exp', 'econ', 'funds', 3),
  ('saf', 'wel', 'food', 2),
  ('sci', 'mil', 'military', 3),
  ('trd', 'pop', 'people', 2),
  ('trd', 'pop', 'funds', 2),
  ('fai', 'saf', 'military', 1),
  ('exp', 'trd', 'funds', 3),
  ('cul', 'wel', 'people', 2);

INSERT INTO policy_bonuses (policy_a, policy_b, stat, amount) VALUES
  ('econ_01', 'trd_01', 'funds', 4),
  ('mil_01', 'saf_01', 'military', 3),
  ('pop_01', 'wel_01', 'people', 3),
  ('sci_02', 'econ_04', 'food', 4),
  ('fai_03', 'cul_01', 'people', 2),
  ('saf_07', 'wel_02', 'food', 3),
  ('exp_01', 'econ_06', 'people', 2),
  ('trd_05', 'mil_09', 'military', 2);

INSERT INTO buildings (id, label, category, blurb, auto_pool) VALUES
  ('farm', '農場', '生産', '勞動產糧。經濟或人口方針會優先把它蓋上平地。', 1),
  ('factory', '工場', '生産', '勞動產資金。有發電廠時工場再加產。', 1),
  ('quarry', '採掘場', '生産', '只能出現在山上，勞動產資金。', 1),
  ('aquafarm', '養殖場', '生産', '建在淺灘，每回合被動產糧。', 1),
  ('power_plant', '發電廠', '生産', '被動產資金，並讓工場加產。', 1),
  ('village', '村', '住居', '人口自然長出的住居，不是點選建造。', 0),
  ('town', '町', '住居', '村的人口夠了會升成町。', 0),
  ('city', '都市', '住居', '町再升一級。人口高之後才看得到。', 0),
  ('onsen_village', '溫泉村', '住居', '溫泉山旁邊的平地才會自己長出來。', 0),
  ('harbor', '港灣', '港湾', '臨海平地。有了就能做糧食貿易。', 1),
  ('shipyard', '造船所', '港湾', '臨海，而且島上要先有港灣。', 1),
  ('breakwater', '防波堤', '港湾', '臨海。鄰格比較不怕海嘯。', 1),
  ('bank', '銀行', '民生', '資金超過上限時先存進來，不必倒掉。', 1),
  ('supermarket', '超市', '民生', '可以用資金買糧食。', 1),
  ('park', '公園', '民生', '讓島安穩一點，旁邊也比較容易長出村子。', 1),
  ('shrine', '神社', '観光', '島分數高，餵飽的時候人口比較穩。', 1),
  ('hotel', '酒店', '観光', '住宿觀光，每回合進一點資金。', 1),
  ('casino', '賭場', '観光', '娛樂觀光，人口越多收入越高。', 1),
  ('airport', '空港', '観光', '觀光收入、誘致與留言小費。', 1),
  ('amusement_park', '遊樂園', '観光', '大型觀光設施，安穩與收入都高。', 1),
  ('monument', '紀念碑', '観光', '國威與分數。怪不太踩得動，旁邊也不容易著火。', 1),
  ('defense', '防衛設施', '軍事', '周圍比較少怪，再蓋一次會自爆清怪。', 1),
  ('missile_base', '飛彈基地', '軍事', '要先有防衛設施。飛彈比較便宜。', 1),
  ('undersea_base', '海底基地', '軍事', '只能出現在深海，觀光看起來像海。', 1),
  ('decoy', '紙糊假設施', '軍事', '看起來像防衛，實際上擋不住。', 1),
  ('university', '大學', '教育', '島分數，發射觀測衛星會打折。', 1),
  ('research_lab', '研究所', '教育', '要先有大學。輕微壓低天災。', 1),
  ('rocket_base', 'ロケット基地', '教育', '解鎖觀測衛星。人口與回合都夠才會出現。', 1),
  ('botanical_garden', '植物園', '民生', '長期投資綠地之後才長得出來，旁邊更容易出現村落。', 1),
  ('market', '中央市場', '民生', '超市連鎖起來之後的中央批發市場，糧食補給更穩。', 1),
  ('seawall', '海堤', '港湾', '比防波堤更晚、更長的海岸防線。', 1),
  ('barracks', '駐屯地', '軍事', '防衛設施連起來之後才有的常駐部隊。', 1),
  ('observatory', '天文台', '教育', '大學之後的天文台，長期研究帶來減災。', 1),
  ('grand_temple', '大神殿', '観光', '神社累積之後的大神殿，國威與安穩都高。', 1),
  ('academy', '研究院', '教育', '研究所再往上一級，需要長時間的資金與人口。', 1),
  ('dockyard', '大船塢', '港湾', '造船所之後的大型船塢，貿易更旺。', 1),
  ('zoo', '動物園', '観光', '植物園之後的動物園，觀光收入再上一層。', 1),
  ('opera_house', '歌劇院', '観光', '大神殿與公園都在之後，島上的文化名所。', 1),
  ('radio_tower', '電波塔', '教育', '天文台之後的通訊塔，減災範圍更廣。', 1),
  ('customs_house', '稅關', '民生', '中央市場之後的稅關，貿易與稅收都更穩。', 1),
  ('arsenal', '兵工廠', '軍事', '駐屯地之後的兵工廠，軍備產能更高。', 1),
  ('floodgate', '水門', '港湾', '海堤之後的水門，臨海設施更耐海嘯。', 1),
  ('industrial_park', '工業團地', '生産', '中央市場與大船塢都在之後的工業團地。', 1),
  ('watchtower', '望樓', '軍事', '駐屯地之後的瞭望塔，覆蓋更遠。', 1),
  ('pilgrim_hall', '參拜會館', '観光', '大神殿之後的參拜會館，信仰旅次更旺。', 1),
  ('clinic', '診療所', '民生', '中央市場之後的診療所，人口更穩。', 1),
  ('bathhouse', '澡堂', '民生', '植物園之後的澡堂，安穩更高。', 1),
  ('nursery', '育兒所', '民生', '診療所之後的育兒所，人口再上一層。', 1),
  ('bell_tower', '鐘樓', '観光', '參拜會館之後的鐘樓，信仰與文化都更旺。', 1),
  ('tide_gate', '潮門', '港湾', '水門之後的潮門，臨海防線拉長。', 1),
  -- 第三層：最晚才出現的一批，要等第二層的設施先在島上。
  ('solar_farm', '太陽能農場', '生産', '工業團地之後的太陽能農場，資金與糧食都同時產。', 1),
  ('metro', '地下鐵', '住居', '育兒所之後的地下鐵，人口與稅收一起往上。', 1),
  ('sky_port', '空中港', '観光', '大船塢之後的空中門戶，觀光收入最高的一層。', 1),
  -- 第四層：一週之內、對得上軸的島會再長出這四座。社倉專門補信仰島的糧。
  ('granary', '社倉', '民生', '神社之後的社倉，把祭典餘糧存起來，冬天比較不容易見底。', 1),
  ('lighthouse', '燈塔', '港湾', '海堤之後的燈塔，夜航與岸邊稅收都比較穩。', 1),
  ('archive', '文書館', '教育', '大學之後的文書館，把島上的紀錄收成可查的分數。', 1),
  ('seed_vault', '種子庫', '生産', '大學或農場之後的種子庫，荒年也能留下下一季的種。', 1),
  -- 第五層：一週之內、對得上軸的島會再長出這兩座。
  ('wharf_office', '埠頭事務所', '港湾', '港灣之後的埠頭事務所，把靠岸的貨單收成稅收。', 1),
  ('study_hall', '講堂', '教育', '大學之後的講堂，把課堂紀錄收成島分數。', 1);

-- 晚期建築的被動產出與島分數（每回合；分數計入島分數）。
UPDATE buildings SET funds_per_turn = 12, food_per_turn = 6, score = 260
  WHERE id = 'botanical_garden';
UPDATE buildings SET funds_per_turn = 10, food_per_turn = 10, score = 220
  WHERE id = 'market';
UPDATE buildings SET funds_per_turn = 6, score = 200 WHERE id = 'seawall';
UPDATE buildings SET funds_per_turn = 4, score = 180 WHERE id = 'barracks';
UPDATE buildings SET funds_per_turn = 8, score = 320 WHERE id = 'observatory';
UPDATE buildings SET funds_per_turn = 14, score = 400 WHERE id = 'grand_temple';
UPDATE buildings SET funds_per_turn = 6, score = 360 WHERE id = 'academy';
UPDATE buildings SET funds_per_turn = 18, score = 340 WHERE id = 'dockyard';
UPDATE buildings SET funds_per_turn = 10, score = 240 WHERE id = 'zoo';
UPDATE buildings SET funds_per_turn = 12, score = 300 WHERE id = 'opera_house';
UPDATE buildings SET funds_per_turn = 6, score = 300 WHERE id = 'radio_tower';
UPDATE buildings SET funds_per_turn = 16, score = 260 WHERE id = 'customs_house';
UPDATE buildings SET funds_per_turn = 8, score = 280 WHERE id = 'arsenal';
UPDATE buildings SET funds_per_turn = 4, score = 220 WHERE id = 'floodgate';
UPDATE buildings SET funds_per_turn = 20, score = 380 WHERE id = 'industrial_park';
UPDATE buildings SET food_per_turn = 4, score = 160 WHERE id = 'watchtower';
UPDATE buildings SET funds_per_turn = 10, score = 280 WHERE id = 'pilgrim_hall';
UPDATE buildings SET food_per_turn = 8, score = 200 WHERE id = 'clinic';
UPDATE buildings SET food_per_turn = 6, score = 180 WHERE id = 'bathhouse';
UPDATE buildings SET food_per_turn = 10, score = 240 WHERE id = 'nursery';
UPDATE buildings SET funds_per_turn = 8, score = 300 WHERE id = 'bell_tower';
UPDATE buildings SET funds_per_turn = 4, score = 200 WHERE id = 'tide_gate';

-- 晚期設施的維持費：越大的設施每回合越花錢。
UPDATE buildings SET upkeep_per_turn = 3 WHERE id = 'botanical_garden';
UPDATE buildings SET upkeep_per_turn = 4 WHERE id = 'market';
UPDATE buildings SET upkeep_per_turn = 2 WHERE id = 'seawall';
UPDATE buildings SET upkeep_per_turn = 5 WHERE id = 'barracks';
UPDATE buildings SET upkeep_per_turn = 6 WHERE id = 'observatory';
UPDATE buildings SET upkeep_per_turn = 7 WHERE id = 'grand_temple';
UPDATE buildings SET upkeep_per_turn = 8 WHERE id = 'academy';
UPDATE buildings SET upkeep_per_turn = 9 WHERE id = 'dockyard';
UPDATE buildings SET upkeep_per_turn = 5 WHERE id = 'zoo';
UPDATE buildings SET upkeep_per_turn = 7 WHERE id = 'opera_house';
UPDATE buildings SET upkeep_per_turn = 6 WHERE id = 'radio_tower';
UPDATE buildings SET upkeep_per_turn = 6 WHERE id = 'customs_house';
UPDATE buildings SET upkeep_per_turn = 7 WHERE id = 'arsenal';
UPDATE buildings SET upkeep_per_turn = 3 WHERE id = 'floodgate';
UPDATE buildings SET upkeep_per_turn = 10 WHERE id = 'industrial_park';
UPDATE buildings SET upkeep_per_turn = 3 WHERE id = 'watchtower';
UPDATE buildings SET upkeep_per_turn = 4 WHERE id = 'pilgrim_hall';
UPDATE buildings SET upkeep_per_turn = 3 WHERE id = 'clinic';
UPDATE buildings SET upkeep_per_turn = 2 WHERE id = 'bathhouse';
UPDATE buildings SET upkeep_per_turn = 4 WHERE id = 'nursery';
UPDATE buildings SET upkeep_per_turn = 3 WHERE id = 'bell_tower';
UPDATE buildings SET upkeep_per_turn = 2 WHERE id = 'tide_gate';

-- 方針自動建設的工程費（規模越大越貴）。早期便宜，後期是主要支出。
UPDATE buildings SET build_cost = 22 WHERE id = 'farm';
UPDATE buildings SET build_cost = 66 WHERE id = 'factory';
UPDATE buildings SET build_cost = 176 WHERE id = 'quarry';
UPDATE buildings SET build_cost = 88 WHERE id = 'aquafarm';
UPDATE buildings SET build_cost = 121 WHERE id = 'power_plant';
UPDATE buildings SET build_cost = 451 WHERE id = 'harbor';
UPDATE buildings SET build_cost = 297 WHERE id = 'shipyard';
UPDATE buildings SET build_cost = 132 WHERE id = 'breakwater';
UPDATE buildings SET build_cost = 286 WHERE id = 'bank';
UPDATE buildings SET build_cost = 176 WHERE id = 'supermarket';
UPDATE buildings SET build_cost = 148 WHERE id = 'park';
UPDATE buildings SET build_cost = 451 WHERE id = 'shrine';
UPDATE buildings SET build_cost = 341 WHERE id = 'hotel';
UPDATE buildings SET build_cost = 616 WHERE id = 'casino';
UPDATE buildings SET build_cost = 836 WHERE id = 'airport';
UPDATE buildings SET build_cost = 1265 WHERE id = 'amusement_park';
UPDATE buildings SET build_cost = 561 WHERE id = 'defense';
UPDATE buildings SET build_cost = 649 WHERE id = 'missile_base';
UPDATE buildings SET build_cost = 1760 WHERE id = 'undersea_base';
UPDATE buildings SET build_cost = 11 WHERE id = 'decoy';
UPDATE buildings SET build_cost = 396 WHERE id = 'university';
UPDATE buildings SET build_cost = 539 WHERE id = 'research_lab';
UPDATE buildings SET build_cost = 1128 WHERE id = 'rocket_base';
UPDATE buildings SET build_cost = 1650 WHERE id = 'monument';
-- 晚期設施：工程費隨層級上升，成為後期最大的資金出口。
UPDATE buildings SET build_cost = 990 WHERE id = 'botanical_garden';
UPDATE buildings SET build_cost = 1100 WHERE id = 'market';
UPDATE buildings SET build_cost = 1320 WHERE id = 'seawall';
UPDATE buildings SET build_cost = 1430 WHERE id = 'barracks';
UPDATE buildings SET build_cost = 1760 WHERE id = 'observatory';
UPDATE buildings SET build_cost = 1980 WHERE id = 'grand_temple';
UPDATE buildings SET build_cost = 2310 WHERE id = 'academy';
UPDATE buildings SET build_cost = 2420 WHERE id = 'dockyard';
UPDATE buildings SET build_cost = 1540 WHERE id = 'zoo';
UPDATE buildings SET build_cost = 2200 WHERE id = 'opera_house';
UPDATE buildings SET build_cost = 2090 WHERE id = 'radio_tower';
UPDATE buildings SET build_cost = 1870 WHERE id = 'customs_house';
UPDATE buildings SET build_cost = 2145 WHERE id = 'arsenal';
UPDATE buildings SET build_cost = 1650 WHERE id = 'floodgate';
UPDATE buildings SET build_cost = 2860 WHERE id = 'industrial_park';
UPDATE buildings SET build_cost = 1650 WHERE id = 'watchtower';
UPDATE buildings SET build_cost = 1815 WHERE id = 'pilgrim_hall';
UPDATE buildings SET build_cost = 1210 WHERE id = 'clinic';
UPDATE buildings SET build_cost = 1045 WHERE id = 'bathhouse';
UPDATE buildings SET build_cost = 2530 WHERE id = 'nursery';
UPDATE buildings SET build_cost = 2365 WHERE id = 'bell_tower';
UPDATE buildings SET build_cost = 1925 WHERE id = 'tide_gate';
-- 第三層建築：最貴的一層，只有大島才付得起。
UPDATE buildings SET build_cost = 2600 WHERE id = 'solar_farm';
UPDATE buildings SET build_cost = 2400 WHERE id = 'metro';
UPDATE buildings SET build_cost = 2900 WHERE id = 'sky_port';

-- 第三層建築的產出、分數與維持費。
UPDATE buildings SET funds_per_turn = 24, food_per_turn = 12, score = 420,
  upkeep_per_turn = 11 WHERE id = 'solar_farm';
UPDATE buildings SET funds_per_turn = 18, food_per_turn = 6, score = 400,
  upkeep_per_turn = 9 WHERE id = 'metro';
UPDATE buildings SET funds_per_turn = 30, food_per_turn = 4, score = 520,
  upkeep_per_turn = 13 WHERE id = 'sky_port';

-- 第四層：社倉偏糧，種子庫也補糧；燈塔與文書館偏資金與分數。
-- 維持費刻意偏高，後期資金才不會整週貼在流動上限。
UPDATE buildings SET funds_per_turn = 4, food_per_turn = 8, score = 280,
  upkeep_per_turn = 6, build_cost = 1200 WHERE id = 'granary';
UPDATE buildings SET funds_per_turn = 14, food_per_turn = 2, score = 300,
  upkeep_per_turn = 10, build_cost = 2300 WHERE id = 'lighthouse';
UPDATE buildings SET funds_per_turn = 10, food_per_turn = 0, score = 340,
  upkeep_per_turn = 9, build_cost = 2200 WHERE id = 'archive';
UPDATE buildings SET funds_per_turn = 6, food_per_turn = 14, score = 310,
  upkeep_per_turn = 8, build_cost = 2150 WHERE id = 'seed_vault';
-- 第五層：埠頭事務所偏資金，講堂偏分數。維持費壓住後期資金。
UPDATE buildings SET funds_per_turn = 8, food_per_turn = 0, score = 260,
  upkeep_per_turn = 8, build_cost = 1800 WHERE id = 'wharf_office';
UPDATE buildings SET funds_per_turn = 6, food_per_turn = 2, score = 300,
  upkeep_per_turn = 7, build_cost = 1900 WHERE id = 'study_hall';

INSERT INTO spawn_rules (
  id, building_id, axis_id, weight, chance_bp, min_turn, min_pop,
  requires_building, max_count
) VALUES
  (1, 'farm', 'econ', 30, 10000, 1, 0, '', 4),
  (2, 'farm', 'pop', 20, 10000, 1, 0, '', 4),
  (3, 'factory', 'econ', 22, 7000, 2, 80, '', 3),
  (4, 'power_plant', 'sci', 16, 10000, 1, 0, '', 2),
  (5, 'power_plant', 'econ', 10, 3500, 3, 100, '', 2),
  (6, 'aquafarm', 'pop', 18, 5500, 2, 0, '', 2),
  (7, 'aquafarm', 'econ', 8, 4000, 2, 0, '', 2),
  (8, 'quarry', 'exp', 14, 6000, 3, 0, '', 2),
  (9, 'harbor', 'trd', 24, 10000, 1, 0, '', 1),
  (10, 'shipyard', 'trd', 16, 5000, 3, 0, 'harbor', 1),
  (11, 'breakwater', 'saf', 26, 10000, 1, 0, '', 3),
  (12, 'defense', 'mil', 24, 10000, 1, 0, '', 2),
  (13, 'decoy', 'mil', 12, 5000, 1, 0, '', 2),
  (14, 'missile_base', 'mil', 10, 4000, 4, 150, 'defense', 1),
  (15, 'shrine', 'fai', 22, 10000, 1, 0, '', 2),
  (16, 'park', 'wel', 20, 10000, 1, 0, '', 3),
  (17, 'park', 'cul', 16, 10000, 1, 0, '', 3),
  (18, 'supermarket', 'wel', 16, 5500, 2, 80, '', 2),
  (19, 'bank', 'econ', 12, 4500, 3, 120, '', 1),
  (20, 'hotel', 'cul', 12, 4000, 3, 100, '', 2),
  (21, 'hotel', 'trd', 8, 3000, 3, 100, '', 2),
  (22, 'university', 'sci', 18, 5000, 3, 120, '', 1),
  (23, 'research_lab', 'sci', 14, 4000, 4, 150, 'university', 1),
  (24, 'monument', 'cul', 8, 2500, 5, 200, '', 1),
  (25, 'monument', 'fai', 6, 2000, 5, 200, '', 1),
  (26, 'airport', 'trd', 8, 2800, 5, 200, '', 1),
  (27, 'casino', 'econ', 8, 3000, 4, 150, '', 1),
  (28, 'amusement_park', 'cul', 8, 2800, 4, 180, '', 1),
  (29, 'amusement_park', 'wel', 6, 2200, 4, 180, '', 1),
  (30, 'rocket_base', 'sci', 6, 2200, 6, 250, '', 1),
  (31, 'undersea_base', 'mil', 4, 800, 8, 400, '', 1),
  (32, 'factory', 'exp', 10, 10000, 1, 0, '', 3),
  -- 每個軸都能長出多種建築。同一軸的種類越多，圖鑑在長期執行時
  -- 才會繼續填，不會停在最早那兩三種。
  (33, 'park', 'saf', 18, 9000, 1, 0, '', 2),
  (34, 'supermarket', 'saf', 12, 5000, 2, 60, '', 2),
  (35, 'harbor', 'saf', 10, 4500, 3, 0, '', 1),
  (36, 'harbor', 'exp', 20, 8000, 2, 0, '', 1),
  (37, 'defense', 'exp', 12, 6000, 3, 100, '', 1),
  (38, 'breakwater', 'exp', 10, 5000, 2, 0, '', 2),
  (39, 'park', 'fai', 14, 7000, 1, 0, '', 2),
  (40, 'hotel', 'fai', 8, 3000, 4, 120, '', 1),
  (41, 'farm', 'wel', 18, 8000, 1, 0, '', 2),
  (42, 'supermarket', 'pop', 16, 8000, 2, 40, '', 2),
  (43, 'park', 'pop', 14, 7000, 1, 0, '', 2),
  (44, 'aquafarm', 'wel', 12, 5000, 2, 0, '', 2),
  (45, 'university', 'cul', 10, 3200, 4, 150, '', 1),
  (46, 'shrine', 'cul', 12, 5000, 2, 60, '', 1),
  (47, 'monument', 'mil', 8, 2000, 6, 220, '', 1),
  (48, 'research_lab', 'mil', 8, 2800, 5, 180, 'university', 1),
  (49, 'bank', 'trd', 12, 4500, 3, 120, '', 1),
  (50, 'supermarket', 'trd', 10, 4000, 2, 60, '', 1),
  (51, 'hotel', 'sci', 8, 2600, 4, 150, '', 1),
  (52, 'monument', 'econ', 6, 1800, 6, 250, '', 1),
  (53, 'airport', 'econ', 6, 2000, 6, 220, '', 1);

-- 後期解鎖：回合、人口之外再加上資金或陸地格數門檻，讓一組方針在長期
-- 執行時還會陸續出現新建築，而不是第 50 小時就停在同一個池子。
INSERT INTO spawn_rules (
  id, building_id, axis_id, weight, chance_bp, min_turn, min_pop,
  requires_building, max_count, min_funds, min_land
) VALUES
  -- 福利／文化／人口：綠地與糧食的長期投資
  (54, 'botanical_garden', 'wel', 14, 5000, 20, 400, 'park', 1, 3000, 18),
  (55, 'botanical_garden', 'cul', 10, 4000, 24, 500, 'park', 1, 3000, 18),
  (56, 'market', 'trd', 14, 5000, 18, 350, 'supermarket', 1, 2500, 16),
  (57, 'market', 'econ', 12, 4500, 22, 400, 'supermarket', 1, 2500, 16),
  -- 信仰／文化：大神殿
  (58, 'grand_temple', 'fai', 12, 4500, 26, 600, 'shrine', 1, 4000, 20),
  (59, 'grand_temple', 'cul', 8, 3200, 30, 700, 'shrine', 1, 4000, 20),
  -- 科技／教育：天文台與研究院
  (60, 'observatory', 'sci', 12, 4500, 24, 600, 'university', 1, 4500, 22),
  (61, 'academy', 'sci', 8, 3000, 34, 900, 'research_lab', 1, 6000, 26),
  (62, 'academy', 'cul', 6, 2600, 36, 900, 'university', 1, 6000, 26),
  -- 防災：海堤（比防波堤更晚、更大）
  (63, 'seawall', 'saf', 16, 5500, 20, 300, 'breakwater', 2, 2500, 18),
  -- 貿易：大船塢
  (64, 'dockyard', 'trd', 10, 3600, 28, 700, 'shipyard', 1, 5000, 24),
  -- 軍事：駐屯地
  (65, 'barracks', 'mil', 14, 5000, 22, 450, 'defense', 1, 3500, 20),
  (66, 'barracks', 'exp', 10, 4000, 24, 500, 'defense', 1, 3500, 20),
  -- 擴張：內陸也要有後期的東西可長
  (67, 'market', 'exp', 8, 3000, 26, 500, 'supermarket', 1, 3000, 18),
  (68, 'seawall', 'exp', 8, 3400, 24, 400, 'breakwater', 1, 2800, 18),
  (69, 'botanical_garden', 'pop', 10, 3800, 22, 450, 'park', 1, 3000, 18);

-- 主軸建築推動副軸：kind='spawn' 加副軸建築的生成權重，
-- kind='disaster' 加副軸的災害機率。只作用在副方針所在的那個軸。
INSERT INTO building_axis_effects (id, building_id, target_axis, kind, amount_bp) VALUES
  (1, 'harbor', 'trd', 'spawn', 4000),
  (2, 'harbor', 'exp', 'spawn', 2500),
  (3, 'shipyard', 'trd', 'disaster', 1500),
  (4, 'dockyard', 'saf', 'spawn', 2000),
  (5, 'breakwater', 'saf', 'spawn', 3500),
  (6, 'seawall', 'saf', 'disaster', -2500),
  (7, 'defense', 'sci', 'spawn', 1500),
  (8, 'missile_base', 'trd', 'disaster', 2000),
  (9, 'shrine', 'cul', 'spawn', 2500),
  (10, 'grand_temple', 'fai', 'disaster', -2000),
  (11, 'park', 'saf', 'spawn', 1500),
  (12, 'botanical_garden', 'pop', 'spawn', 3000),
  (13, 'university', 'sci', 'spawn', 3000),
  (14, 'academy', 'cul', 'spawn', 2500),
  (15, 'supermarket', 'pop', 'spawn', 2000),
  (16, 'market', 'econ', 'spawn', 2500),
  (17, 'bank', 'trd', 'spawn', 2500),
  (18, 'airport', 'trd', 'spawn', 3000),
  (19, 'hotel', 'trd', 'spawn', 2000),
  (20, 'casino', 'cul', 'spawn', 2000),
  (21, 'factory', 'econ', 'disaster', 1200),
  (22, 'barracks', 'mil', 'disaster', -1800),
  (23, 'monument', 'fai', 'spawn', 2000),
  (24, 'farm', 'pop', 'spawn', 1500),
  (25, 'aquafarm', 'wel', 'spawn', 2000),
  -- 災害側的聯動：主軸設施讓副軸本來就會招來的災更重或更輕。
  (26, 'airport', 'trd', 'disaster', 1200),
  (27, 'factory', 'mil', 'disaster', 1000),
  (28, 'university', 'saf', 'disaster', -1500),
  (29, 'park', 'sci', 'disaster', -800),
  (30, 'shrine', 'pop', 'disaster', -1000),
  (31, 'defense', 'econ', 'disaster', 900),
  (32, 'barracks', 'exp', 'disaster', -900),
  (33, 'observatory', 'saf', 'disaster', -2000),
  (34, 'seawall', 'trd', 'spawn', 2000),
  (35, 'dockyard', 'exp', 'spawn', 2500),
  (36, 'academy', 'sci', 'spawn', 3000),
  (37, 'grand_temple', 'cul', 'spawn', 3000),
  (38, 'harbor', 'exp', 'disaster', 900),
  (39, 'dockyard', 'mil', 'spawn', 2000),
  (40, 'market', 'sci', 'spawn', 2000),
  (41, 'industrial_park', 'sci', 'spawn', 2500),
  (42, 'farm', 'saf', 'spawn', 1500),
  (43, 'bank', 'saf', 'disaster', -600),
  (44, 'factory', 'exp', 'spawn', 2000),
  (45, 'market', 'exp', 'spawn', 2000),
  (46, 'barracks', 'cul', 'spawn', 2000),
  (47, 'monument', 'cul', 'spawn', 2500),
  (48, 'defense', 'pop', 'spawn', 1500),
  (49, 'watchtower', 'saf', 'spawn', 2500),
  (50, 'barracks', 'saf', 'disaster', -800),
  (51, 'defense', 'wel', 'spawn', 1500),
  (52, 'hotel', 'econ', 'spawn', 2000),
  (53, 'academy', 'econ', 'spawn', 2500),
  (54, 'monument', 'mil', 'spawn', 2000),
  (55, 'amusement_park', 'exp', 'spawn', 2000),
  (56, 'zoo', 'wel', 'spawn', 2500),
  (57, 'opera_house', 'wel', 'spawn', 2500),
  (58, 'shrine', 'econ', 'spawn', 2000),
  (59, 'pilgrim_hall', 'mil', 'spawn', 2000),
  (60, 'grand_temple', 'exp', 'spawn', 2500),
  (61, 'park', 'wel', 'spawn', 2000),
  (62, 'power_plant', 'econ', 'spawn', 2000),
  (63, 'radio_tower', 'econ', 'spawn', 2500),
  (64, 'academy', 'mil', 'spawn', 2000),
  (65, 'observatory', 'fai', 'spawn', 2000),
  (66, 'university', 'pop', 'spawn', 2000),
  (67, 'research_lab', 'exp', 'spawn', 2000),
  (68, 'university', 'wel', 'spawn', 2000),
  (69, 'clinic', 'econ', 'spawn', 2000),
  (70, 'supermarket', 'mil', 'spawn', 1500),
  (71, 'park', 'cul', 'spawn', 2000),
  (72, 'farm', 'fai', 'spawn', 1500),
  (73, 'supermarket', 'trd', 'spawn', 2000),
  (74, 'clinic', 'exp', 'spawn', 2000),
  (75, 'hotel', 'cul', 'spawn', 2000),
  (76, 'customs_house', 'fai', 'spawn', 2000),
  (77, 'harbor', 'sci', 'spawn', 2000),
  (78, 'market', 'wel', 'spawn', 2000),
  (79, 'harbor', 'econ', 'spawn', 2500),
  (80, 'radio_tower', 'mil', 'spawn', 2000),
  (81, 'park', 'cul', 'disaster', -700),
  (82, 'seawall', 'fai', 'spawn', 2000),
  (83, 'floodgate', 'wel', 'spawn', 2000),
  (84, 'market', 'cul', 'spawn', 2000),
  (85, 'harbor', 'fai', 'spawn', 2000),
  (86, 'barracks', 'pop', 'spawn', 1500),
  (87, 'seawall', 'wel', 'spawn', 2000),
  (88, 'supermarket', 'econ', 'spawn', 2000),
  (89, 'farm', 'mil', 'disaster', -500),
  (90, 'zoo', 'cul', 'spawn', 2500),
  (91, 'botanical_garden', 'fai', 'spawn', 2000),
  (92, 'amusement_park', 'trd', 'spawn', 2000),
  (93, 'bathhouse', 'exp', 'spawn', 2000);

-- 第二層後期建築：要求第一層後期建築先在島上，所以發現時間更晚。
INSERT INTO spawn_rules (
  id, building_id, axis_id, weight, chance_bp, min_turn, min_pop,
  requires_building, max_count, min_funds, min_land
) VALUES
  (70, 'zoo', 'wel', 12, 4200, 40, 900, 'botanical_garden', 1, 6000, 26),
  (71, 'zoo', 'cul', 10, 3800, 44, 1000, 'botanical_garden', 1, 6000, 26),
  (72, 'opera_house', 'cul', 10, 3600, 48, 1200, 'grand_temple', 1, 7000, 28),
  (73, 'opera_house', 'fai', 8, 3000, 52, 1300, 'grand_temple', 1, 7000, 28),
  (74, 'radio_tower', 'sci', 10, 3600, 46, 1100, 'observatory', 1, 6500, 27),
  (75, 'radio_tower', 'saf', 8, 3200, 50, 1000, 'seawall', 1, 6500, 27),
  (76, 'customs_house', 'trd', 12, 4200, 42, 1000, 'market', 1, 6000, 26),
  (77, 'arsenal', 'mil', 10, 3600, 46, 1000, 'barracks', 1, 6500, 27),
  (78, 'floodgate', 'saf', 12, 4200, 44, 900, 'seawall', 1, 6000, 26),
  (79, 'industrial_park', 'econ', 10, 3600, 48, 1200, 'market', 1, 7000, 28),
  (80, 'industrial_park', 'exp', 10, 3800, 46, 1100, 'dockyard', 1, 7000, 28),
  (81, 'watchtower', 'mil', 10, 3600, 40, 800, 'barracks', 1, 5000, 24),
  (82, 'pilgrim_hall', 'fai', 10, 3600, 44, 900, 'grand_temple', 1, 6000, 26),
  (83, 'clinic', 'pop', 12, 4200, 38, 800, 'supermarket', 1, 5000, 24),
  (84, 'bathhouse', 'wel', 10, 3800, 42, 900, 'botanical_garden', 1, 5500, 25),
  (85, 'nursery', 'pop', 10, 3600, 56, 1300, 'clinic', 1, 8000, 30),
  (86, 'bell_tower', 'fai', 10, 3400, 58, 1300, 'pilgrim_hall', 1, 8000, 30),
  (87, 'tide_gate', 'saf', 10, 3400, 56, 1200, 'floodgate', 1, 8000, 30);

-- 第三層後期建築：要等第二層的先出現，所以這是一週之外才看得到的內容。
-- 只給三個軸（生産／人口／觀光），免得每個軸都長同一套。
INSERT INTO spawn_rules (
  id, building_id, axis_id, weight, chance_bp, min_turn, min_pop,
  requires_building, max_count, min_funds, min_land
) VALUES
  (88, 'solar_farm', 'econ', 12, 4200, 52, 1200, 'industrial_park', 1, 5000, 28),
  (89, 'solar_farm', 'sci', 10, 3800, 56, 1200, 'industrial_park', 1, 5000, 28),
  (90, 'metro', 'pop', 12, 4200, 50, 1200, 'nursery', 1, 5000, 28),
  (91, 'metro', 'wel', 10, 3800, 54, 1200, 'nursery', 1, 5000, 28),
  (92, 'sky_port', 'trd', 12, 4200, 54, 1200, 'dockyard', 1, 5200, 30),
  (93, 'sky_port', 'cul', 10, 3800, 58, 1200, 'opera_house', 1, 5200, 30);

-- 第四層：門檻落在第二層與第三層之間，一週之內對得上軸的島看得到。
-- 社倉走信仰／福利，燈塔走防災／貿易，文書館走文化／科技，種子庫走科技／人口。
INSERT INTO spawn_rules (
  id, building_id, axis_id, weight, chance_bp, min_turn, min_pop,
  requires_building, max_count, min_funds, min_land
) VALUES
  (94, 'granary', 'fai', 14, 5200, 40, 800, 'shrine', 1, 2200, 22),
  (95, 'granary', 'wel', 10, 4200, 44, 900, 'shrine', 1, 2200, 22),
  (96, 'lighthouse', 'saf', 12, 4400, 34, 700, 'seawall', 1, 3200, 20),
  (97, 'lighthouse', 'trd', 10, 3800, 38, 800, 'harbor', 1, 3200, 20),
  (98, 'archive', 'cul', 12, 4400, 34, 700, 'university', 1, 3400, 20),
  (99, 'archive', 'sci', 10, 3800, 38, 800, 'university', 1, 3400, 20),
  (100, 'seed_vault', 'sci', 12, 4400, 36, 750, 'university', 1, 3600, 20),
  (101, 'seed_vault', 'pop', 10, 4000, 40, 800, 'farm', 1, 3600, 20);

-- 第五層：埠頭事務所走貿易／擴張，講堂走科技／文化。
INSERT INTO spawn_rules (
  id, building_id, axis_id, weight, chance_bp, min_turn, min_pop,
  requires_building, max_count, min_funds, min_land
) VALUES
  (102, 'wharf_office', 'trd', 12, 4800, 30, 650, 'harbor', 1, 2400, 20),
  (103, 'wharf_office', 'exp', 10, 4200, 34, 700, 'harbor', 1, 2400, 20),
  (104, 'study_hall', 'sci', 12, 4800, 30, 650, 'university', 1, 2600, 20),
  (105, 'study_hall', 'cul', 10, 4200, 34, 700, 'university', 1, 2600, 20);

-- 防波堤本來只走防災／擴張。文化、福利、科技、人口也留一條生成，
-- 一週裡才有機會看到減免；門檻與機率仍由這張表決定，不是保證出現。
-- 信仰／軍事兩組糧食本來就緊，這輪不加，免得冬天更早見底。
INSERT INTO spawn_rules (
  id, building_id, axis_id, weight, chance_bp, min_turn, min_pop,
  requires_building, max_count
) VALUES
  (106, 'breakwater', 'cul', 10, 4200, 10, 120, '', 1),
  (107, 'breakwater', 'wel', 10, 4200, 10, 120, '', 1),
  (108, 'breakwater', 'sci', 10, 4200, 10, 120, '', 1),
  (109, 'breakwater', 'pop', 10, 4200, 10, 120, '', 1);

INSERT INTO disasters (id, label, chance_bp, severity_bp_per_land, mark, mark_r, mark_g, mark_b, mark_shape) VALUES
  ('blight', '蟲害', 1800, 350, 'blight', 120, 90, 30, 'circle'),
  ('gale', '強風', 1600, 300, 'gale', 230, 230, 240, 'bar'),
  ('rumor', '地震謠言', 1200, 250, 'rumor', 90, 60, 140, 'diamond'),
  ('tide', '小潮汛', 2200, 400, 'tide', 30, 130, 170, 'ring'),
  ('unrest', '騷動', 1400, 320, 'unrest', 170, 50, 40, 'square'),
  ('drought', '旱魃', 1100, 330, 'drought', 190, 160, 60, 'bar'),
  ('plague', '疫病', 900, 380, 'plague', 120, 180, 120, 'ring'),
  ('slump', '景氣低迷', 1300, 300, 'slump', 90, 90, 100, 'square'),
  -- 新災：鹽害只打臨海大島的糧食，離島潮直接吃人口，兩者都有自己的印。
  ('salting', '鹽害', 1000, 420, 'salting', 150, 120, 200, 'cross'),
  ('exodus', '離島潮', 700, 360, 'exodus', 200, 120, 60, 'tri'),
  -- 新災：濃霧吃資金與一點糧食，秋冬比較容易來。顏色獨立；形狀沿用既有圓印，
  -- 新形狀要改 view.py，這輪不改畫面。
  ('fog', '濃霧', 1800, 280, 'fog', 70, 90, 110, 'circle');

-- stat: funds, food, people, military, or building.
-- building with a negative amount removes one SQL-placed building.
-- These rows only move meters, so a later fire／typhoon／quake／tsunami
-- may mark the cell but does not take the building down.
INSERT INTO disaster_effects (disaster_id, stat, amount) VALUES
  ('blight', 'food', -12),
  ('gale', 'funds', -6),
  ('gale', 'food', -4),
  ('rumor', 'funds', -5),
  ('tide', 'funds', -8),
  ('unrest', 'people', -4),
  ('unrest', 'funds', -4),
  ('drought', 'food', -9),
  ('drought', 'people', -2),
  ('plague', 'people', -6),
  ('plague', 'food', -3),
  ('slump', 'funds', -10),
  ('salting', 'food', -14),
  ('salting', 'funds', -5),
  ('exodus', 'people', -9),
  ('exodus', 'funds', -6),
  ('fog', 'funds', -7),
  ('fog', 'food', -2);

-- 防波堤先擋潮與風，海堤再擋霧與鹽。數字是少扣多少，不是機率。
INSERT INTO disaster_mitigations (id, building_id, disaster_id, stat, reduce_amount) VALUES
  (1, 'breakwater', 'tide', 'funds', 3),
  (2, 'breakwater', 'gale', 'funds', 2),
  (3, 'breakwater', 'gale', 'food', 1),
  (4, 'breakwater', 'fog', 'funds', 2),
  (5, 'seawall', 'tide', 'funds', 4),
  (6, 'seawall', 'fog', 'funds', 2),
  (7, 'seawall', 'fog', 'food', 1),
  (8, 'seawall', 'salting', 'food', 4),
  (9, 'seawall', 'salting', 'funds', 2),
  (10, 'lighthouse', 'fog', 'funds', 2),
  -- 防衛設施早就在信仰／軍事島上，不另蓋、不搶糧。只擋強風與鹽害，
  -- 免得跟防波堤、海堤、燈塔疊在一起把濃霧減成零損失。
  (11, 'defense', 'gale', 'funds', 2),
  (12, 'defense', 'gale', 'food', 1),
  (13, 'defense', 'salting', 'food', 2);

INSERT INTO disaster_mods (disaster_id, axis_id, chance_delta_bp) VALUES
  ('blight', 'saf', -1000),
  ('blight', 'sci', -400),
  ('gale', 'saf', -900),
  ('gale', 'exp', 150),
  ('rumor', 'saf', -1000),
  ('tide', 'saf', -1400),
  ('tide', 'exp', 200),
  ('unrest', 'wel', -700),
  ('unrest', 'mil', 20000),
  ('blight', 'econ', 6000),
  ('blight', 'pop', 4000),
  ('gale', 'cul', 6000),
  ('gale', 'wel', 3000),
  ('rumor', 'fai', 6000),
  ('rumor', 'sci', 4000),
  ('tide', 'trd', 6000),
  ('tide', 'exp', 4000),
  -- 新災與十軸的關係：防災一律壓低，其他軸各有偏高的一兩種。
  ('drought', 'saf', -900),
  ('drought', 'pop', 6000),
  ('drought', 'wel', 4000),
  ('drought', 'econ', 2500),
  ('plague', 'saf', -800),
  ('plague', 'pop', 5000),
  ('plague', 'trd', 4500),
  ('plague', 'sci', 2000),
  ('slump', 'saf', -600),
  ('slump', 'econ', 5000),
  ('slump', 'trd', 4000),
  ('slump', 'cul', 3000),
  -- 鹽害：臨海／貿易／擴張的島比較容易吃到，防災壓低。
  ('salting', 'saf', -1100),
  ('salting', 'trd', 5000),
  ('salting', 'exp', 3500),
  ('salting', 'econ', 2000),
  -- 離島潮：人口／福利取向的島更容易走人，軍事與防災壓低。
  ('exodus', 'saf', -700),
  ('exodus', 'mil', -900),
  ('exodus', 'pop', 4500),
  ('exodus', 'wel', 4000),
  ('exodus', 'cul', 2500),
  -- 濃霧：防災壓低，其餘軸都留一點機會，一週裡才真的打得下來。
  ('fog', 'saf', -800),
  ('fog', 'trd', 3500),
  ('fog', 'exp', 2500),
  ('fog', 'cul', 4200),
  ('fog', 'econ', 1600),
  ('fog', 'mil', 1800),
  ('fog', 'fai', 1500),
  ('fog', 'sci', 1400),
  ('fog', 'pop', 1200),
  ('fog', 'wel', 2800);

-- 怪獸踐踏的代價：每一個 target 都至少有一列 chance_bp = 10000 的保證損失，
-- 所以每次踐踏都會真的扣到東西，方針建築仍然不會被拆（只有 level 與 funds／
-- food 會動）。amount 是 7 格、無其他設施時的基準量，之後隨島的規模與發展
-- 程度放大：60 格、34 座設施的島，設施踐踏一次約是基準的 15 倍。
INSERT INTO monster_stomp_effects (
  id, target, stat, amount, scale_bp_per_land, scale_bp_per_building,
  floor_abs, cap_abs, cap_share_bp, chance_bp
) VALUES
  -- 方針建築：受創仍在，但修繕要錢、糧食被糟蹋，運氣不好還會掉一級。
  (1, 'facility', 'funds', 8, 1700, 220, 3, 400, 1500, 10000),
  (2, 'facility', 'food', 3, 500, 80, 1, 120, 600, 10000),
  (3, 'facility', 'level', 1, 0, 0, 1, 1, 10000, 7000),
  -- 非方針建築：會被踩毀（程式原有的路徑），另外還有清運與修地的支出。
  (4, 'plain', 'funds', 5, 1300, 160, 2, 240, 1200, 10000),
  (5, 'plain', 'food', 2, 500, 60, 1, 100, 500, 10000),
  -- 空地：地表被踏過，莊稼與稅收都受損；沒有建築可拆也一樣有代價。
  -- 後期島上大部分是空地，踏空地的糧食刻意壓到最低（原本 3/1000/100 會把
  -- 糧倉吃光），資金仍是實質損失。
  (6, 'land', 'funds', 3, 1000, 110, 1, 160, 800, 10000),
  (7, 'land', 'food', 1, 200, 20, 1, 40, 300, 10000),
  -- 紀念碑屹立不搖，但每次踩踏都要花錢清理與修補。
  (8, 'monument', 'funds', 2, 800, 90, 1, 100, 600, 10000),
  -- 防衛設施擋下來的踐踏：省下大筆損失，仍要付一筆修繕費。
  (9, 'saved', 'funds', 1, 600, 70, 1, 80, 500, 10000);

-- 季節循環：四段共 168 小時，剛好一週。第一段（春）維持原本數字，
-- 所以短局與既有量測不受影響；夏／秋／冬才把基本產出與災害機率推開。
-- 怪獸種類。每一隻的行為都在這張表上：走動機率、滯留回合、色塊顏色與形狀，
-- 以及 monster_stomp_mods 裡的踐踏倍率。程式不認識任何一種怪獸的名字。
INSERT INTO monsters (
  id, label, color_r, color_g, color_b, glyph, hp, move_bp, dwell_turns,
  spawn_weight, min_turn, min_pop, blurb, extra_step_bp, harden_parity
) VALUES
  ('inora', '伊諾拉', 70, 200, 90, 'square', 1, 7500, 12, 30, 3, 150,
   '一般的怪獸：走得勤、什麼都踩，待十二個回合就走', 0, -1),
  ('gleaner', '拾穗鬼', 214, 168, 40, 'diamond', 1, 9000, 6, 26, 4, 200,
   '只吃糧食的怪：跑得快，資金幾乎不碰，糧食吃得凶，待六個回合', 0, -1),
  ('wrecker', '拆屋魔', 168, 92, 178, 'ring', 1, 4000, 5, 24, 5, 220,
   '專拆設施的怪：走得慢，待五個回合就走，專打設施等級', 0, -1),
  ('loiterer', '滯留靈', 96, 148, 196, 'tri', 1, 0, 7, 20, 6, 250,
   '不肯走的怪：站著不動，待七個回合，資金損失特別重', 0, -1),
  ('sanjira', '珊吉拉', 200, 70, 70, 'ring', 2, 6200, 9, 8, 88, 260,
   '奇數回合硬化：飛彈打不穿，要等偶數回合', 0, 1),
  ('dark_inora', '暗伊諾拉', 40, 50, 90, 'square', 2, 8000, 8, 7, 92, 280,
   '有時一回合走兩格，體力比伊諾拉厚', 3800, -1),
  ('ghost_inora', '霧影伊諾拉', 180, 190, 210, 'tri', 1, 4800, 6, 6, 96, 300,
   '步伐不定：可能不動，也可能連走兩格', 7200, -1),
  ('mecha_inora', '機巧伊諾拉', 120, 120, 130, 'diamond', 2, 7000, 7, 0, 1, 0,
   '交戰時由鄰島派來，不會自己出現', 0, -1);

-- 每種怪獸對每種損失的倍率（10000 = 原樣，0 = 完全不碰）。
-- funds／food 乘在損失量上；level 乘在「掉一級」的機率上。
-- 每一隻都留一點資金倍率：連紀念碑與被防衛擋下的踐踏都要付修繕費，
-- 否則會出現「這隻怪踩了卻什麼都沒掉」的零損失踐踏。
INSERT INTO monster_stomp_mods (monster_id, stat, scale_bp) VALUES
  ('inora', 'funds', 10000),
  ('inora', 'food', 10000),
  ('inora', 'level', 10000),
  ('gleaner', 'funds', 2000),
  ('gleaner', 'food', 15000),
  ('gleaner', 'level', 0),
  ('wrecker', 'funds', 1500),
  ('wrecker', 'food', 500),
  ('wrecker', 'level', 25000),
  ('loiterer', 'funds', 30000),
  ('loiterer', 'food', 4000),
  ('loiterer', 'level', 5000),
  ('sanjira', 'funds', 9000),
  ('sanjira', 'food', 11000),
  ('sanjira', 'level', 4000),
  ('dark_inora', 'funds', 12000),
  ('dark_inora', 'food', 8000),
  ('dark_inora', 'level', 14000),
  ('ghost_inora', 'funds', 7000),
  ('ghost_inora', 'food', 6000),
  ('ghost_inora', 'level', 2000),
  ('mecha_inora', 'funds', 11000),
  ('mecha_inora', 'food', 5000),
  ('mecha_inora', 'level', 9000);

INSERT INTO seasons (id, label, sort, hours, food_bp, funds_bp, disaster_chance_bp, blurb) VALUES
  ('spring', '春', 1, 42, 10000, 10000, 0, '產出與災害機率維持原樣'),
  ('summer', '夏', 2, 42, 10800, 11000, 200, '產出最好，但海象差、災害也比較多'),
  ('autumn', '秋', 3, 42, 12000, 9800, -150, '收成最好，稅收略減，災害比較少'),
  ('winter', '冬', 4, 42, 8500, 8800, 100, '產出最低，疫病、旱魃與濃霧更容易來');

INSERT INTO season_disaster_mods (season_id, disaster_id, chance_delta_bp) VALUES
  ('summer', 'tide', 900),
  ('summer', 'gale', 700),
  ('summer', 'drought', 500),
  ('summer', 'blight', 300),
  ('autumn', 'blight', 500),
  ('autumn', 'gale', 300),
  ('autumn', 'salting', 400),
  ('winter', 'plague', 800),
  ('winter', 'drought', 400),
  ('winter', 'exodus', 300),
  ('winter', 'blight', -400),
  ('winter', 'tide', -500),
  ('spring', 'salting', -200),
  ('autumn', 'fog', 500),
  ('winter', 'fog', 700),
  ('summer', 'fog', -200);

INSERT INTO sim_constants (key, value) VALUES
  ('secondary_percent', '50'),
  ('sql_path', 'hakoniwa/sql/hakoniwa_sim.sql'),
  -- 自給糧食：每格陸地每回合的基本產量。沒有農場的組合靠它撐住，
  -- 人口到飽和就不再長，不會一路餓死。
  ('food_per_land', '4'),
  -- 島自己長大：平地不夠蓋時，填一格臨海地要花的資金。
  ('land_reclaim_funds', '120'),
  -- 填海時保留的淺灘格數下限：海岸線不會被吃掉。
  ('keep_shallow_min', '6'),
  -- 工程費隨島變大而增加：每多一格陸地，工程費 +building_cost_land_bp（萬分比）。
  -- 這是後期真正的資金出口，規模越大花得越多。
  ('building_cost_land_bp', '200'),
  -- 設施升級：後期可以一直買的資金出口。每次付 build_cost × level ×
  -- upgrade_cost_bp/10000，等級上限 upgrade_max_level；每級加分與加產出。
  ('upgrade_max_level', '5'),
  -- 都市維護費：每小時從「當回合總收入」抽一個比例。收入越大抽得越多，
  -- 所以島再大也永遠花得掉，且不會把島抽到破產（建設費仍有預算）。
  ('civic_upkeep_income_bp', '2700'),
  ('civic_upkeep_min', '0'),
  ('upgrade_cost_bp', '7000'),
  ('upgrade_score_per_level', '40'),
  ('upgrade_yield_bp', '2500'),
  -- 升級前先留一筆建設準備金，圖鑑才會先填滿。
  ('upgrade_funds_floor', '4500'),
  -- 災害頻率：每小時抽一次的機率（萬分比）。開局低（安靜的一小時是常態），
  -- 每多一格陸地加一點，上限保證不會變成每小時都有。
  ('disaster_chance_bp', '900'),
  ('disaster_chance_land_bp', '45'),
  ('disaster_chance_cap_bp', '4000'),
  -- 基本稅收：每格陸地每回合的資金。沒有工場的組合也撐得住維護費。
  ('funds_per_land', '6'),
  -- 人口成長只在這一回合有糧食盈餘時發生，成長量上限＝盈餘。
  ('pop_growth_min_surplus', '1'),
  -- 每一次踐踏的最少資金支出。怪獸自己的倍率再低（例如拾穗鬼幾乎不碰資金），
  -- 也要留下這一筆，否則會出現「踩了卻什麼都沒掉」的零損失踐踏。
  ('monster_stomp_min_funds', '1'),
  -- 友好島際貿易：關係到友好之後，有港灣的島每小時可能跟鄰島換糧換資。
  ('friendly_trade_min_relation', '40'),
  ('friendly_trade_chance_bp', '1200'),
  ('friendly_trade_food', '24'),
  ('friendly_trade_funds', '10'),
  -- 交戰時鄰島可能派來機巧伊諾拉。
  ('mecha_dispatch_chance_bp', '400'),
  ('mecha_dispatch_relation', '-40'),
  -- 海賊船掠奪的糧食。資金區間寫在 island_events 的 pirate_raid 列。
  ('pirate_raid_food', '12');

-- 箱庭諸島2／S.E 補上的每小時變化。數字只在這些表裡，程式只負責執行。
-- 天氣每小時抽一次；島嶼事件各自擲機率。季節改天氣權重與事件權重。

CREATE TABLE weathers (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  weight INTEGER NOT NULL,
  blurb TEXT NOT NULL
);

CREATE TABLE season_weather_mods (
  season_id TEXT NOT NULL REFERENCES seasons(id),
  weather_id TEXT NOT NULL REFERENCES weathers(id),
  weight_delta INTEGER NOT NULL,
  PRIMARY KEY (season_id, weather_id)
);

-- kind：forest_trees 雨後林木增加；blackout_funds 雷電停電扣資金；
-- quarry_funds 雪天採掘減收；drought_pop 晴天日照、都市人口下降。
CREATE TABLE weather_effects (
  weather_id TEXT NOT NULL REFERENCES weathers(id),
  kind TEXT NOT NULL,
  amount INTEGER NOT NULL,
  chance_bp INTEGER NOT NULL,
  PRIMARY KEY (weather_id, kind)
);

CREATE TABLE island_events (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  chance_bp INTEGER NOT NULL,
  min_land INTEGER NOT NULL DEFAULT 0,
  min_turn INTEGER NOT NULL DEFAULT 1,
  chain_bp INTEGER NOT NULL DEFAULT 0,
  chain_max INTEGER NOT NULL DEFAULT 1,
  keep_land INTEGER NOT NULL DEFAULT 5,
  funds_min INTEGER NOT NULL DEFAULT 0,
  funds_max INTEGER NOT NULL DEFAULT 0,
  blurb TEXT NOT NULL
);

CREATE TABLE season_event_mods (
  season_id TEXT NOT NULL REFERENCES seasons(id),
  event_id TEXT NOT NULL REFERENCES island_events(id),
  chance_delta_bp INTEGER NOT NULL,
  PRIMARY KEY (season_id, event_id)
);

INSERT INTO weathers (id, label, weight, blurb) VALUES
  ('clear', '晴', 50, '日照可能讓都市少一些人'),
  ('cloudy', '曇', 20, '平穩的一小時'),
  ('rain', '雨', 15, '林木長得比較快'),
  ('thunder', '雷', 10, '可能停電，工場收入受損'),
  ('snow', '雪', 5, '採掘場收入可能下降');

INSERT INTO season_weather_mods (season_id, weather_id, weight_delta) VALUES
  ('summer', 'clear', 12),
  ('summer', 'thunder', 8),
  ('summer', 'snow', -5),
  ('autumn', 'rain', 10),
  ('autumn', 'cloudy', 6),
  ('autumn', 'clear', -8),
  ('winter', 'snow', 18),
  ('winter', 'clear', -10),
  ('winter', 'rain', -6),
  ('spring', 'rain', 4);

INSERT INTO weather_effects (weather_id, kind, amount, chance_bp) VALUES
  ('rain', 'forest_trees', 80, 10000),
  ('thunder', 'blackout_funds', 12, 2000),
  ('snow', 'quarry_funds', 6, 4000),
  ('clear', 'drought_pop', 4, 1000);

INSERT INTO island_events (
  id, label, chance_bp, min_land, min_turn, chain_bp, chain_max,
  keep_land, funds_min, funds_max, blurb
) VALUES
  ('meteor', '隕石', 55, 0, 2, 5000, 3, 5, 0, 0,
   '落點變成海，一半機會再落一發'),
  ('giant_meteor', '巨大隕石', 18, 8, 6, 0, 1, 6, 0, 0,
   '爆心變海，鄰格變淺灘，再外圈變荒地'),
  ('subsidence', '地盤沈下', 70, 36, 24, 0, 1, 28, 0, 0,
   '大島的臨海陸地陷成淺灘，部分淺灘退回海'),
  ('buried_treasure', '埋藏金', 90, 0, 1, 0, 1, 0, 80, 220,
   '島上忽然挖到一筆資金'),
  ('ore_vein', '礦脈', 60, 0, 4, 0, 1, 0, 120, 280,
   '有山或採掘場時可能挖到礦脈'),
  ('famine_ruin', '飢荒毀損', 1800, 0, 1, 0, 1, 0, 0, 0,
   '糧食不足時，農場工場與軍事設施可能荒廢'),
  ('treasure_ship', '寶船', 70, 0, 18, 0, 1, 0, 50, 120,
   '有港灣或造船所時，寶船可能靠岸留下資金'),
  ('pirate_raid', '海賊船', 45, 0, 22, 0, 1, 0, 8, 18,
   '有港灣時，海賊可能掠走資金與糧食'),
  ('good_catch', '豐漁', 80, 0, 10, 0, 1, 0, 16, 36,
   '有港灣或養殖場時，近海可能豐收'),
  ('good_harvest', '豐作', 75, 0, 8, 0, 1, 0, 14, 32,
   '有農場時，田裡可能多收一季'),
  ('immigrants', '移住希望', 55, 0, 16, 0, 1, 0, 2, 6,
   '糧食有餘時，可能有人想搬來島上'),
  ('tourism_boom', '觀光熱潮', 50, 0, 20, 0, 1, 0, 18, 40,
   '有空港、酒店或遊樂園時，遊客可能忽然變多');

INSERT INTO season_event_mods (season_id, event_id, chance_delta_bp) VALUES
  ('summer', 'subsidence', 40),
  ('summer', 'meteor', 20),
  ('summer', 'good_catch', 25),
  ('autumn', 'buried_treasure', 20),
  ('autumn', 'treasure_ship', 20),
  ('winter', 'ore_vein', 15),
  ('winter', 'meteor', 10),
  ('spring', 'ore_vein', 10),
  ('spring', 'good_catch', 15),
  ('summer', 'good_harvest', 20),
  ('autumn', 'good_harvest', 25),
  ('spring', 'immigrants', 15),
  ('summer', 'tourism_boom', 20),
  ('autumn', 'tourism_boom', 10);

