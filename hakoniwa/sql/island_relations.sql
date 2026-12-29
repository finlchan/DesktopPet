-- hakoniwa/sql/island_relations.sql
-- 島際關係與交戰。由 simdb 在 hakoniwa_sim.sql、advisor_content.sql 之後
-- 載入同一個記憶體 SQLite。程式不寫死鄰島名字、關係漂移或攻擊傷害。
--
-- 表：
--   neighbor_islands     系統自主運行的鄰島（方針、開局量表、種子）
--   axis_temper          每個方針軸的敵意與親和，用來算每小時關係漂移
--   relation_bands       關係分數對應的稱呼（友好／平常／緊張／交惡／交戰）
--   island_attacks       交惡之後可抽出的攻擊種類
--   island_attack_effects 每種攻擊打在防守方哪個量表
--
-- 玩家不下令攻擊。關係由雙方主方針的軸每小時自己走，掉到交惡門檻
-- 之後系統依機率互相攻擊，傷害寫進同一本歷史記錄。

CREATE TABLE neighbor_islands (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  primary_policy TEXT NOT NULL REFERENCES policies(id),
  secondary_policy TEXT NOT NULL REFERENCES policies(id),
  start_funds INTEGER NOT NULL,
  start_food INTEGER NOT NULL,
  start_people INTEGER NOT NULL,
  start_military INTEGER NOT NULL,
  sim_seed INTEGER NOT NULL,
  sort INTEGER NOT NULL
);

CREATE TABLE axis_temper (
  axis_id TEXT PRIMARY KEY REFERENCES axes(id),
  hostility INTEGER NOT NULL,
  affinity INTEGER NOT NULL
);

CREATE TABLE relation_bands (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  min_score INTEGER NOT NULL,
  max_score INTEGER NOT NULL,
  sort INTEGER NOT NULL
);

CREATE TABLE island_attacks (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  -- 關係分數必須 ≤ 這個值才抽得到這種攻擊（愈負愈兇）。
  max_relation INTEGER NOT NULL,
  chance_bp INTEGER NOT NULL,
  military_cost INTEGER NOT NULL,
  min_military INTEGER NOT NULL,
  weight INTEGER NOT NULL
);

CREATE TABLE island_attack_effects (
  attack_id TEXT NOT NULL REFERENCES island_attacks(id),
  stat TEXT NOT NULL,
  amount INTEGER NOT NULL,
  -- 攻方每 10 點軍備再加減的量（amount 為負時，scale 也為負＝打更重）。
  scale_per_10_military INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (attack_id, stat)
);

INSERT INTO neighbor_islands (
  id, name, primary_policy, secondary_policy,
  start_funds, start_food, start_people, start_military, sim_seed, sort
) VALUES
  ('npc-coral', '珊瑚灘島', 'trd_08', 'wel_04', 900, 720, 160, 2, 101, 1),
  ('npc-pine',  '松風島',   'cul_01', 'fai_03', 820, 680, 130, 3, 202, 2),
  ('npc-iron',  '鐵礁島',   'mil_03', 'exp_05', 1100, 540, 210, 14, 303, 3);

INSERT INTO axis_temper (axis_id, hostility, affinity) VALUES
  ('econ', 1, 1),
  ('mil',  4, 0),
  ('cul',  0, 2),
  ('fai',  1, 2),
  ('sci',  1, 1),
  ('pop',  1, 1),
  ('trd',  0, 3),
  ('saf',  2, 1),
  ('exp',  3, 0),
  ('wel',  0, 3);

INSERT INTO relation_bands (id, label, min_score, max_score, sort) VALUES
  ('ally',    '友好',  40, 100, 1),
  ('calm',    '平常',  10,  39, 2),
  ('tense',   '緊張', -39,   9, 3),
  ('hostile', '交惡', -69, -40, 4),
  ('war',     '交戰', -100, -70, 5);

INSERT INTO island_attacks (
  id, label, max_relation, chance_bp, military_cost, min_military, weight
) VALUES
  ('raid',     '襲擾', -40, 1400, 1, 2, 5),
  ('blockade', '封鎖', -45, 900, 1, 3, 3),
  ('strike',   '砲擊', -55, 800, 2, 6, 2);

INSERT INTO island_attack_effects (attack_id, stat, amount, scale_per_10_military) VALUES
  ('raid',     'funds',    -4, -1),
  ('raid',     'food',     -2,  0),
  ('raid',     'military', -1,  0),
  ('blockade', 'funds',    -6, -1),
  ('blockade', 'food',     -3,  0),
  ('blockade', 'people',   -1,  0),
  ('strike',   'funds',    -8, -1),
  ('strike',   'food',     -2,  0),
  ('strike',   'people',   -1,  0),
  ('strike',   'military', -1,  0);

INSERT INTO sim_constants (key, value) VALUES
  ('relation_start', '18'),
  ('relation_min', '-100'),
  ('relation_max', '100'),
  ('relation_hostile', '-40'),
  ('relation_attack_min_turn', '12'),
  ('relation_attack_cooldown', '8'),
  ('relation_idle_hostility', '1'),
  ('relation_idle_affinity', '1'),
  -- 防守方軍備每 10 點減傷的萬分比。上限避免完全免傷。
  ('relation_defense_bp_per_10', '800'),
  ('relation_defense_cap_bp', '4000'),
  -- 軍事軸出手時機率加權；貿易／福利軸降低。
  ('relation_mil_chance_bp', '900'),
  ('relation_peace_chance_bp', '-500'),
  -- 攻擊造成的糧食損失上限，避免把本來就緊的方針島打餓。
  ('relation_food_floor', '80'),
  ('relation_food_hit_cap', '4'),
  ('relation_people_floor', '40'),
  -- 交惡之後的資金下限。攻擊扣款與之後的建設、維護、災害、踐踏都不能再往下花。
  ('relation_funds_floor', '400'),
  -- 交惡之後軍備不打到 0，松風島這類不加軍備的方針還能繼續襲擾。
  ('relation_military_floor', '2'),
  -- 交惡島每小時把軍備補回開局值，最多補這麼多。
  ('relation_military_recover', '1'),
  -- 軍備放大傷害時最多算到這麼多，避免後期軍備把一次襲擾打成掏空。
  ('relation_scale_military_cap', '40'),
  -- 攻擊打掉的人口裡，有多少以難民身分流到攻方。5000 = 一半。
  ('relation_refugee_share_bp', '5000');
