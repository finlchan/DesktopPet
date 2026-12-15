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

## 這一版 / What is in this build

- 10 個軸、100 條政策：經濟、軍事、文化、信仰、科技、人口、貿易、防災、擴張、福利。
  10 axes, 100 policies.
- 島嶼每小時自行結算一次；關窗後仍會補算（有上限）。
  The island settles once per hour; missed hours catch up (capped).
- 建築圖鑑取代舊的建築選單：建築與災害隨島嶼發展而出現。
  The 建築圖鑑 codex replaces the old build menu.
- 87 條生成規則（含後期層級）、8 種災害、跨軸交互作用。
  87 spawn rules with late tiers, 8 disasters, cross-axis effects.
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
