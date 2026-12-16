# 箱庭島 Hakoniwa Island — standalone release

A separate program from Desktop Pet. It installs nothing and touches none of
your Desktop Pet settings, shortcuts, document folders, or pet images.

## 下載與執行 / Download and run

1. 下載 `HakoniwaIsland.exe`（單一檔案，免安裝）。
   Download `HakoniwaIsland.exe` (single file, no installer).
2. 放到任何資料夾後直接執行。第一次執行會在旁邊建立
   `hakoniwa_island_config.json` 與 `Data\`。
   Put it in any folder and run it. On first run it creates
   `hakoniwa_island_config.json` and `Data\` beside itself.
3. 把整個資料夾保留在一起，換位置時一併搬移。
   Keep the folder together; move it as a whole.

Windows SmartScreen 可能提示未知發行者，選擇「仍要執行」。
SmartScreen may warn about an unknown publisher — choose "Run anyway".

## 這一版的新內容 / New in this build

- **怪獸踐踏有代價。** 每次踐踏都照 `monster_stomp_effects` 扣資金、糧食或設施等級，
  隨島的規模與設施數放大，且有下限與單次上限。方針自動長出來的建築仍然不會被拆，
  日誌寫出實際落帳的數字（例：`伊諾拉踐踏 (8,9)；資金 -34、糧食 -12、設施等級 -1`），
  方格資訊保留最近一次損失。
  Every stomp now costs funds, food, or a facility level, scaled by island size and
  building count, with a floor and a per-stomp cap. Policy-grown buildings still
  survive; the log and the cell panel report the real amounts.
- **四種怪獸。** 伊諾拉（方塊，什麼都踩）、拾穗鬼（菱形，只吃糧食）、
  拆屋魔（圓，專打設施等級）、滯留靈（三角，站著不動但資金 ×3）。
  標籤、顏色、形狀、走動、滯留與倍率全部查 `monsters` 表，出場另有回合與人口門檻。
  Four monsters, all data-driven: label, color, glyph, movement, dwell time and
  per-stat multipliers come from the SQL tables, with turn and population gates.
- **季節循環。** 一小時一回合、168 小時一週，分春（1–42）／夏（43–84）／秋（85–126）／
  冬（127–168）。每季改每格基本產出與災害機率，部分災害在特定季節更容易出現。
  換季有公告，資訊頁的「島嶼身分」多了季節行。
  A four-season cycle over the 168-hour week changes per-land yields and disaster
  odds, with an announcement line and a season row on the 基本資料 page.
- **兩場新災。** 鹽害（紫叉，只吃臨海的貿易／擴張大島）與離島潮（橙三角，吃人口）。
  十場災各有自己的顏色與形狀，印記在地圖上留著，重開還在。
  Two new disasters (鹽害, 離島潮); ten disasters now, each with its own mark.
- **三座第三層建築。** 太陽能農場、地下鐵、空中港：要有第二層前驅、50 小時以上、
  資金 5,000 以上、28 格陸地才會自然出現，有產出、分數與維持費。
  Three third-tier late buildings, spawn-only, gated behind earlier tiers.
- **秘書助理：五位顧問。** 瑟蕾娜（財政）、米菈（農務）、潮音（港務）、燈里（觀光）、
  磐（防災）。每位有自己的加成、口頭禪與建議語句；加成每小時結算時寫進歷史記錄。
  Five advisors with their own bonuses, quips and advice lines; the bonus lands in
  the hourly settlement and the history.
- **顧問五級養成。** 見習 → 上手 → 熟手 → 老練 → 首席（任職 0／12／36／72／120 小時，
  加成 ×1.00 → ×1.52）。等級存在島上、每位顧問各一份，換人不歸零。
  Five advisor ranks by hours served, kept per advisor and preserved across switches.
- **顧問事件。** 14 則狀態觸發的偶發事件（提案、突發靈感、巡田、考察、倦勤、抱怨…），
  一週大約 20 次，只印實際落帳的數字。
  Fourteen state-triggered advisor events, about twenty a week.
- **12 個新成就與解鎖建築。** 一晝夜、二十格、五百島民、博覽島、雙港、雙社、多難興邦、
  更新迭代、模範設施、晚期光景、富庫、島威遠播（合計 16 個）。其中五個解鎖建築：
  海堤、大船塢、大神殿可自行建設，天文台、研究院更容易自然出現。
  Twelve new achievements (16 total) with five building unlocks — three become
  hand-placeable, two spawn more often.

## 原有內容 / Already there

- 10 個軸、100 條政策：經濟、軍事、文化、信仰、科技、人口、貿易、防災、擴張、福利。
  10 axes, 100 policies.
- 島嶼每小時自行結算一次；關窗後仍會補算（有上限）。
  The island settles once per hour; missed hours catch up (capped).
- 建築圖鑑取代舊的建築選單：建築與災害隨島嶼發展而出現。
  The 建築圖鑑 codex replaces the old build menu.
- 93 條生成規則（含後期層級）、10 種災害、跨軸交互作用。
  93 spawn rules with late tiers, 10 disasters, cross-axis effects.
- 存檔在 `Data\hakoniwa_island.json`，可備份或刪除後重開新島。
  The save is `Data\hakoniwa_island.json`; back it up or delete it for a new island.

## 選用：連線伺服器 / Optional server

在視窗的「設定 · 伺服器連線」填入伺服器網址與 API key 後，由伺服器負責結算。
不填則在本機結算。
Fill in the server URL and API key under 設定 · 伺服器連線 and the server owns
the hourly settle. Leave it blank to settle locally.

## 注意 / Notes

- 這一版仍標示為 WIP（未完成），玩法與數值都可能再調整。
  This build is still marked WIP; rules and numbers may change.
- 這是獨立程式，不是 Desktop Pet 的一部分，也不會更新 Desktop Pet。
  This is a separate program — it is not part of Desktop Pet and does not update it.
