-- hakoniwa/sql/advisor_content.sql
-- 島資訊三頁的「秘書助理」與「成就」內容。全部資料驅動，程式裡不寫死文案或數值。
--
-- 這個檔由 simdb 在 hakoniwa_sim.sql 之後載入同一個記憶體 SQLite，所以它可以
-- 讀既有表（sim_constants）也可以補自己的表。把顧問池、建議語句、新成就放在
-- 這裡，是為了讓 hakoniwa_sim.sql 的改動維持在最小。
--
-- 表：
--   advisors            顧問池（3–5 位）。口頭禪、加成、佔位角色顏色。
--   advisor_effects     每位顧問的加成（stat + 萬分比 bp）。可一人多列。
--   advisor_advice      建議語句。依「當下狀態」的指標門檻挑，不是固定一句。
--   achievements        新成就（條件、一次性分數、每回合加成、解鎖建築）。
--   achievement_unlocks 成就要解鎖的建築，以及解鎖方式。
--
-- 加成只作用在玩家看得到的收支：資金收入、糧食產量、島分數。單位是萬分比
-- （800 = +8%），跟 sim_constants 其他 bp 常數一致。

CREATE TABLE advisors (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  title TEXT NOT NULL,
  -- 一句口頭禪：指派時與島資訊頁顯示。
  quip TEXT NOT NULL,
  blurb TEXT NOT NULL,
  -- 2D 動態角色的佔位色塊（正式素材後補）。主色 + 輔色。
  color_r INTEGER NOT NULL,
  color_g INTEGER NOT NULL,
  color_b INTEGER NOT NULL,
  accent_r INTEGER NOT NULL,
  accent_g INTEGER NOT NULL,
  accent_b INTEGER NOT NULL,
  sort INTEGER NOT NULL
);

CREATE TABLE advisor_effects (
  advisor_id TEXT NOT NULL REFERENCES advisors(id),
  -- funds = 資金收入、food = 糧食產量、score = 島分數
  stat TEXT NOT NULL,
  bp INTEGER NOT NULL,
  PRIMARY KEY (advisor_id, stat)
);

CREATE TABLE advisor_advice (
  id INTEGER PRIMARY KEY,
  -- '' = 任何顧問都能說；有值就代表該顧問專屬的一句。
  advisor_id TEXT NOT NULL DEFAULT '',
  -- 條件一：metric cmp threshold。cmp: lt/le/gt/ge/eq/always
  metric TEXT NOT NULL,
  cmp TEXT NOT NULL,
  threshold INTEGER NOT NULL,
  -- 條件二（選用）：'' 表示只看條件一。兩個條件都成立才入選。
  metric_b TEXT NOT NULL DEFAULT '',
  cmp_b TEXT NOT NULL DEFAULT '',
  threshold_b INTEGER NOT NULL DEFAULT 0,
  -- 優先級越高越先說（同一級裡面依權重抽）。權重讓每個小時的說法有變化。
  priority INTEGER NOT NULL,
  weight INTEGER NOT NULL,
  -- 文案；可用 {food}、{funds}、{land}、{free_land}、{disasters} 等佔位。
  text TEXT NOT NULL
);

CREATE TABLE achievements (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  -- 玩家看到的條件說明。
  blurb TEXT NOT NULL,
  -- 條件：metric cmp threshold。metric 支援 turn/land/population/funds/food/
  -- score/codex/building（arg = 建築 id）/disasters/late_facilities/
  -- upgrades/max_level/buildings。
  metric TEXT NOT NULL,
  cmp TEXT NOT NULL,
  arg TEXT NOT NULL DEFAULT '',
  threshold INTEGER NOT NULL,
  -- 一次性島分數。
  points INTEGER NOT NULL DEFAULT 0,
  -- 每回合加成（萬分比）。與顧問加成走同一條計算路徑。
  funds_bp INTEGER NOT NULL DEFAULT 0,
  food_bp INTEGER NOT NULL DEFAULT 0,
  score_bp INTEGER NOT NULL DEFAULT 0,
  sort INTEGER NOT NULL
);

CREATE TABLE achievement_unlocks (
  achievement_id TEXT NOT NULL REFERENCES achievements(id),
  building_id TEXT NOT NULL,
  -- placeable：這座建築變成可以自己蓋（本來只有 spawn_rules 長得出來）。
  -- prereq：解除這座建築的前置建築要求（BUILDING_UNLOCK_PREREQS）。
  -- spawn_weight：這座建築的 spawn_rules 權重 +amount_bp（與生成表連動）。
  kind TEXT NOT NULL,
  amount_bp INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (achievement_id, building_id, kind)
);

-- 指派／更換顧問的交接費（資金）。最初版免費，之後要收費改這一個常數。
INSERT INTO sim_constants (key, value) VALUES ('advisor_switch_cost', '0');

-- 顧問養成：任職回合累積成熟練度，等級把顧問自己的加成按 scale_bp 放大。
-- 熟練度記在島上（每位顧問各一份），換人不會歸零，換回來就看得出來。
CREATE TABLE advisor_levels (
  level INTEGER PRIMARY KEY,
  -- 升到這一級需要的累積任職回合（含）。
  duty_turns INTEGER NOT NULL,
  -- 加成倍率：10000 = 表上的原值，11500 = +15%。
  scale_bp INTEGER NOT NULL,
  -- 玩家看到的一句話。
  label TEXT NOT NULL
);
INSERT INTO advisor_levels (level, duty_turns, scale_bp, label) VALUES
  (1, 0, 10000, '見習'),
  (2, 12, 11000, '上手'),
  (3, 36, 12200, '熟手'),
  (4, 72, 13600, '老練'),
  (5, 120, 15200, '首席');

-- 顧問事件：每小時擲一次。條件與建議語句同一套 metric／cmp，另有機率與權重。
-- 事件只寫一行日誌，並可小幅改動資金／糧食／分數；玩家看到的是那一行。
CREATE TABLE advisor_events (
  id INTEGER PRIMARY KEY,
  -- '' = 任何顧問都可能遇到；有值代表該顧問專屬。
  advisor_id TEXT NOT NULL DEFAULT '',
  metric TEXT NOT NULL,
  cmp TEXT NOT NULL,
  threshold INTEGER NOT NULL DEFAULT 0,
  -- 這一小時擲中的機率（萬分比）。
  chance_bp INTEGER NOT NULL,
  weight INTEGER NOT NULL,
  title TEXT NOT NULL,
  text TEXT NOT NULL,
  funds INTEGER NOT NULL DEFAULT 0,
  food INTEGER NOT NULL DEFAULT 0,
  -- 分數是存量，直接加在島分數上（不經轉輪，所以不必對帳）。
  score INTEGER NOT NULL DEFAULT 0
);

INSERT INTO advisor_events (
  id, advisor_id, metric, cmp, threshold, chance_bp, weight, title, text,
  funds, food, score
) VALUES
  -- 顧問提案（好的小事）。文案不提數字：實際收支由程式接在句尾，
  -- 這樣歷史記錄才對得上轉輪。
  (1, '', 'turn', 'ge', 4, 260, 4, '提案',
   '{advisor} 提案：把倉庫的存量重新對過一遍，省下一些。', 3, 0, 0),
  (2, '', 'turn', 'ge', 6, 220, 4, '突發靈感',
   '{advisor} 忽然想到一種新配法，這小時的產出更順了。', 2, 2, 0),
  (3, '', 'land', 'ge', 9, 200, 3, '巡田',
   '{advisor} 巡了一圈，抓出幾處浪費。', 0, 4, 0),
  (4, '', 'codex', 'ge', 5, 160, 3, '考察',
   '{advisor} 去看了島上幾座設施，寫了一份考察筆記。', 0, 0, 12),
  (5, '', 'funds', 'gt', 2000, 180, 3, '調度',
   '{advisor} 把閒置資金挪去週轉。', 5, 0, 0),
  (6, '', 'disasters', 'ge', 2, 200, 3, '安撫',
   '{advisor} 連夜安撫受災的居民，島上沒有亂起來。', 0, 0, 8),
  -- 離職風險（壞的小事）
  (7, '', 'food', 'lt', 400, 220, 3, '倦勤',
   '{advisor} 看著見底的糧倉，語氣有點疲。', 0, -2, 0),
  (8, '', 'funds', 'lt', 500, 200, 3, '抱怨',
   '{advisor} 抱怨經費太少，這小時的帳對得特別慢。', -2, 0, 0),
  (9, '', 'turn', 'ge', 24, 120, 2, '倦怠',
   '{advisor} 連續任職太久了，說想休一天；士氣小跌。', 0, 0, -10),
  -- 顧問專屬
  (10, 'serena', 'funds', 'gt', 1500, 240, 4, '理財',
   '瑟蕾娜 把幾筆稅收提前收了回來。', 6, 0, 0),
  (11, 'mira', 'food', 'gt', 300, 240, 4, '輪作',
   '米菈 換了一輪作物，田裡的收成好了一點。', 0, 6, 0),
  (12, 'shione', 'land', 'ge', 7, 240, 4, '潮汐',
   '潮音 算準潮汐，漁獲多了一些。', 2, 4, 0),
  (13, 'akari', 'population', 'ge', 200, 240, 4, '帶團',
   '燈里 帶了一團訪客繞島，講得比我預期好。', 0, 0, 15),
  (14, 'gan', 'disasters', 'ge', 1, 240, 4, '整備',
   '磐 把防波堤再檢查一次，這小時安穩了點。', 0, 0, 10);

INSERT INTO advisors (
  id, name, title, quip, blurb,
  color_r, color_g, color_b, accent_r, accent_g, accent_b, sort
) VALUES
  ('serena', '瑟蕾娜', '財政顧問', '「錢要花在刀口上。」',
   '看緊國庫，資金收入小幅上揚。', 222, 168, 96, 58, 46, 38, 1),
  ('mira', '米菈', '農務顧問', '「土不會騙人。」',
   '盯農地與配給，糧食產量小幅上揚。', 120, 190, 110, 40, 62, 40, 2),
  ('shione', '潮音', '港務顧問', '「順風就出海。」',
   '港務與糧運都懂一點，資金與糧食各有一點加成。', 96, 168, 214, 30, 52, 74, 3),
  ('akari', '燈里', '觀光嚮導', '「人多的地方就有生意。」',
   '把名勝講成故事，島分數小幅上揚。', 232, 132, 168, 74, 40, 56, 4),
  ('gan', '磐', '防災參謀', '「先想壞天氣。」',
   '什麼都補一點：資金、糧食、分數各有小加成。', 150, 150, 160, 44, 44, 52, 5);

INSERT INTO advisor_effects (advisor_id, stat, bp) VALUES
  ('serena', 'funds', 800),
  ('mira', 'food', 900),
  ('shione', 'funds', 400),
  ('shione', 'food', 400),
  ('akari', 'score', 700),
  ('gan', 'funds', 300),
  ('gan', 'food', 200),
  ('gan', 'score', 300);

-- 建議語句。優先級高的先說；同一級別裡依權重抽，所以相鄰小時不會一直同一句。
-- 有 25% 的小時會改說下一級的一句，讓安靜的時候也有別的說法。
INSERT INTO advisor_advice (
  id, advisor_id, metric, cmp, threshold, metric_b, cmp_b, threshold_b,
  priority, weight, text
) VALUES
  -- 糧食見底
  (1, '', 'food', 'lt', 150, '', '', 0, 95, 4,
   '糧食只剩 {food}，先轉糧食配給或農業本位，別讓人餓著。'),
  (2, '', 'food', 'lt', 150, 'population', 'gt', 400, 96, 2,
   '糧食只剩 {food} 而人口 {population} 這麼多，配給再慢就要掉人了。'),
  -- 資金見底
  (3, '', 'funds', 'lt', 300, '', '', 0, 90, 4,
   '資金只剩 {funds}，貴的軍備先停一停，或走自由港市回血。'),
  -- 災害頻繁
  (4, '', 'disasters', 'ge', 8, '', '', 0, 88, 3,
   '最近記錄到 {disasters} 場災害，換防災副方針，或補幾座防波堤。'),
  -- 土地不足
  (5, '', 'free_land', 'le', 1, '', '', 0, 80, 3,
   '可用的平地只剩 {free_land} 格，擴張方針會自己填海，也可以手動先開一格。'),
  (6, '', 'land', 'lt', 10, 'turn', 'ge', 6, 42, 2,
   '陸地只有 {land} 格，島還很小；早點填海，晚期設施才有地方站。'),
  -- 糧食偏緊
  (7, '', 'food', 'lt', 450, 'turn', 'ge', 12, 65, 3,
   '糧食 {food} 不算寬裕，配一條糧食方針會安穩些。'),
  -- 資金過剩
  (8, '', 'funds', 'gt', 3500, '', '', 0, 60, 3,
   '資金 {funds} 已經過剩，拿去升級設施，或蓋貴一點的建築。'),
  -- 設施等級低
  (9, '', 'upgrades', 'eq', 0, 'turn', 'ge', 12, 45, 3,
   '設施都還在一級，餘錢可以拿去升級，每級都加分並放大產出。'),
  -- 晚期設施還沒出現
  (10, '', 'late_facilities', 'eq', 0, 'turn', 'ge', 24, 50, 3,
   '晚期設施還沒長出來；資金與陸地再推上去，圖鑑才會繼續填。'),
  -- 圖鑑還很薄
  (11, '', 'codex', 'lt', 4, 'turn', 'ge', 10, 38, 2,
   '圖鑑只有 {codex} 種建築，換一條不同軸的副方針，會長出別的東西。'),
  -- 人口太少
  (12, '', 'population', 'lt', 250, 'turn', 'ge', 8, 40, 2,
   '人口 {population} 偏少，福利或人口方針能讓島熱鬧起來。'),
  -- 分數落後
  (13, '', 'score', 'lt', 1500, 'turn', 'ge', 30, 35, 2,
   '島分數只有 {score}，神社、紀念碑、大學這類名所比工廠划算。'),
  -- 開局
  (14, '', 'turn', 'le', 3, '', '', 0, 30, 4,
   '島才剛開始，先把主副方針定下來，其餘交給每小時結算。'),
  -- 平靜時的幾句，輪流說
  (15, '', 'always', 'always', 0, '', '', 0, 0, 3,
   '島上一切正常，照這條路走下去就好。'),
  (16, '', 'always', 'always', 0, '', '', 0, 0, 2,
   '今天沒有大事，我把帳冊再對一遍。'),
  (17, '', 'always', 'always', 0, '', '', 0, 0, 2,
   '風平浪靜。要不要試著換一條副方針，看看別的建築？'),
  (18, '', 'always', 'always', 0, 'turn', 'ge', 48, 5, 2,
   '跑了一段時間了，該把餘錢壓在升級上，不是一直蓋新的。'),
  -- 顧問專屬的一句（優先於通用語句）
  (19, 'serena', 'funds', 'gt', 2000, '', '', 0, 70, 4,
   '手上有 {funds} 資金，我建議先升級，再談新工程。'),
  (20, 'serena', 'always', 'always', 0, '', '', 0, 5, 2,
   '帳我都對過了，沒有漏掉的小錢。'),
  (21, 'mira', 'food', 'lt', 600, '', '', 0, 68, 4,
   '糧倉只有 {food}，農務方針要早一步下，田不會當天就長出來。'),
  (22, 'mira', 'always', 'always', 0, '', '', 0, 4, 2,
   '田裡的狀態不錯，我盯著水跟肥。'),
  (23, 'shione', 'free_land', 'le', 3, '', '', 0, 66, 3,
   '平地只剩 {free_land} 格，港邊還有位置；填海之後我來安排碼頭。'),
  (24, 'shione', 'always', 'always', 0, '', '', 0, 4, 2,
   '今天的風向適合出海，糧食進口會便宜一點。'),
  (25, 'akari', 'score', 'lt', 2500, 'turn', 'ge', 20, 64, 3,
   '島分數 {score}，名所太少；遊客不會為工廠而來。'),
  (26, 'akari', 'always', 'always', 0, '', '', 0, 4, 2,
   '我把島上的看點寫成小冊子了，下次印多一點。'),
  (27, 'gan', 'disasters', 'ge', 5, '', '', 0, 62, 4,
   '最近有 {disasters} 場災害，防災副方針與防波堤要排在前面。'),
  (28, 'gan', 'always', 'always', 0, '', '', 0, 4, 2,
   '屋頂都檢查過了，下一場雨不至於出事。');

-- 新成就。條件門檻刻意放在「開島前幾小時到不了」的位置，舊的四個成就照舊。
-- 加成是萬分比，只動玩家看得到的資金收入、糧食產量與島分數。
INSERT INTO achievements (
  id, label, blurb, metric, cmp, arg, threshold, points,
  funds_bp, food_bp, score_bp, sort
) VALUES
  ('turn_24', '一晝夜', '回合 24', 'turn', 'ge', '', 24, 60, 100, 0, 0, 1),
  ('land_20', '二十格', '陸地 20 格', 'land', 'ge', '', 20, 80, 200, 0, 0, 2),
  ('pop_500', '五百島民', '人口 500', 'population', 'ge', '', 500, 80, 0, 200, 0, 3),
  ('codex_8', '博覽島', '圖鑑 8 種建築', 'codex', 'ge', '', 8, 100, 100, 100, 0, 4),
  ('harbor_2', '雙港', '港灣 2 座', 'building', 'ge', 'harbor', 2, 120, 200, 0, 0, 5),
  ('shrine_2', '雙社', '神社 2 座', 'building', 'ge', 'shrine', 2, 120, 0, 0, 200, 6),
  ('disaster_3', '多難興邦', '經歷 3 場災害', 'disasters', 'ge', '', 3, 60, 100, 150, 0, 7),
  ('upgrade_4', '更新迭代', '設施共升 4 級', 'upgrades', 'ge', '', 4, 80, 200, 0, 0, 8),
  ('lvl_3', '模範設施', '任一座設施 Lv.3', 'max_level', 'ge', '', 3, 80, 150, 150, 0, 9),
  ('late_3', '晚期光景', '晚期設施 3 座', 'late_facilities', 'ge', '', 3, 140, 0, 0, 300, 10),
  ('funds_5000', '富庫', '資金 5000', 'funds', 'ge', '', 5000, 60, 0, 0, 200, 11),
  ('score_4000', '島威遠播', '島分數 4000', 'score', 'ge', '', 4000, 120, 0, 0, 300, 12),
  -- 這輪新建築各有一座成就。條件是島上真的有那一座，加成保持小額。
  ('granary_1', '社倉入庫', '社倉 1 座', 'building', 'ge', 'granary', 1, 70, 0, 80, 0, 13),
  ('lighthouse_1', '燈塔點亮', '燈塔 1 座', 'building', 'ge', 'lighthouse', 1, 70, 50, 0, 50, 14),
  ('archive_1', '文書入館', '文書館 1 座', 'building', 'ge', 'archive', 1, 70, 0, 0, 80, 15),
  ('seed_vault_1', '種子入庫', '種子庫 1 座', 'building', 'ge', 'seed_vault', 1, 70, 0, 80, 0, 16),
  ('wharf_office_1', '埠頭開張', '埠頭事務所 1 座', 'building', 'ge', 'wharf_office', 1, 70, 80, 0, 0, 17),
  ('study_hall_1', '講堂開課', '講堂 1 座', 'building', 'ge', 'study_hall', 1, 70, 0, 0, 80, 18);

-- 部分成就解鎖建築，與 spawn_rules 的生成條件連動：
--   placeable 讓本來只有 spawn_rules 長得出來的晚期建築變成可以自己蓋；
--   spawn_weight 直接把該建築的生成權重往上推。
INSERT INTO achievement_unlocks (achievement_id, building_id, kind, amount_bp) VALUES
  ('codex_8', 'seawall', 'placeable', 0),
  ('codex_8', 'seawall', 'spawn_weight', 1500),
  ('harbor_2', 'dockyard', 'placeable', 0),
  ('harbor_2', 'dockyard', 'spawn_weight', 1500),
  ('shrine_2', 'grand_temple', 'placeable', 0),
  ('shrine_2', 'grand_temple', 'spawn_weight', 2000),
  ('late_3', 'observatory', 'spawn_weight', 1200),
  ('score_4000', 'academy', 'spawn_weight', 1200),
  -- 部分成就把後續建築的生成權重往上推，或讓它變成可以自己蓋。
  ('granary_1', 'seed_vault', 'spawn_weight', 1200),
  ('lighthouse_1', 'floodgate', 'spawn_weight', 1000),
  ('archive_1', 'study_hall', 'placeable', 0),
  ('archive_1', 'study_hall', 'spawn_weight', 1200),
  ('seed_vault_1', 'granary', 'spawn_weight', 1000),
  ('wharf_office_1', 'sky_port', 'spawn_weight', 1200),
  ('study_hall_1', 'academy', 'spawn_weight', 1200);
