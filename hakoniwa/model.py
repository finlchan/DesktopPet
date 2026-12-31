"""In-memory island state + simplified Hakoniwa Islands 2–inspired turn loop.

v1 deepen: catalog place costs, terrain commands (整地／填海／植林／伐採／造山／掘削),
forest tree growth + timber→funds, farm／工場／採掘場 production with labor
assignment (農場優先), optional population stub, visitor guestbook (name + text),
color-block monster events (飛彈 stub), village/town/city building evolution +
fire/typhoon/quake/volcano/tsunami disaster stubs, 防衛設施／飛彈基地 color-block
buildings (spawn/stomp/missile stubs), 港灣／造船所／貿易輸出（臨海色塊；糧食→資金）,
紀念碑色塊＋簡易島分數／安穩（國威；抗踩踏；抑火災如森）,
山岳地形＋採掘場色塊（僅山上；產資）,
防波堤色塊（臨海；減海嘯）＋海底油田（掘削／探油；被動產資；枯竭）,
銀行／超市／神社色塊（變體：資金緩衝、買糧、分數／安穩加成）,
公園色塊＋誘致活動（都市計畫：安穩／生村加成；定本誘致 1000）,
空港色塊＋觀光訪客增益（交通／觀光收入／留言小費／誘致加成）,
ロケット基地色塊＋觀測衛星發射（減震／海嘯／噴火；變體啟發費用）,
酒店／賭場色塊＋娛樂觀光收入（變體：住宿／賭場觀光名所；費用估算見常數）,
大學／研究所色塊＋輕量研究 buff（變體：下一科技折扣／減災；費用估算見常數）,
養殖場色塊（變體：淺灘產糧）／遊樂園色塊（變體：依人口觀光收入）／
發電廠色塊（SE 電力 stub：被動產資＋工場供電加產）,

海底基地色塊（定本：深海飛彈基地；觀光偽裝成海）＋紙糊假設施（ハリボテ）＋觀光偽裝（飛彈基地→森；紙糊→防衛）.

Color-block placeholders only — user art later.
"""

from __future__ import annotations

import calendar
import random
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .grid import GRID_SIZE, center_cluster, neighbors

# Visitor guestbook limits (島際留言板 v1).
MAX_GUEST_NAME = 24
MAX_GUEST_TEXT = 200
MAX_GUEST_COMMENTS = 100

# ---------------------------------------------------------------------------
# Catalog-inspired costs (箱庭諸島2 定本；億円／噸 units as soft placeholders)
# See docs/hakoniwa-content-catalog.md
# ---------------------------------------------------------------------------
COST_FARM = 20          # 農場整備
COST_FACTORY = 100      # 工場建設
COST_QUARRY = 300       # 採掘場整備（定本 300 億；僅山上）
COST_LANDFILL = 150     # 埋め立て：海→淺灘 or 淺灘→荒地
COST_LEVEL = 5          # 整地：荒地→平地（亦可清建築；山→荒地）
COST_RAISE = 100        # 造山／隆起 stub：荒地／平地→山（本機短局；定本多靠噴火）
COST_EXCAVATE = 200     # 掘削：陸→淺灘／淺灘→海；海上掘削可找海底油田
COST_AFFOREST = 50      # 植林：平地→森
COST_HARVEST = 0        # 伐採：森→平地（免費；木材瞬售）
COST_MISSILE = 20       # ミサイル発射 stub（定本 20 億／發；無基地時）
COST_MISSILE_CHEAP = 10 # 有飛彈基地時較便宜
COST_MISSILE_BASE = 300 # ミサイル基地（定本 300 億）
COST_DEFENSE = 1000     # 防衛施設（定本 1000 億）
COST_DECOY = 1          # ハリボテ／紙糊假設施（定本 1 億；外觀像防衛、無實防、易毀）
COST_HARBOR = 800       # 港灣（變體／改造常見 800 億；須臨海）
COST_SHIPYARD = 500     # 造船所（變體常見 500 億；須臨海）
COST_BREAKWATER = 200   # 防波堤（變體／防災；臨海；減海嘯）
COST_MONUMENT = 9999    # 記念碑建造（定本 9999 億；國威／順位用）
COST_BANK = 500         # 銀行（變體／App：超上限存款緩衝）
COST_SUPERMARKET = 300  # 超市（變體：資金買糧食）
COST_SHRINE = 800       # 神社（變體：島分數／安穩加成）
COST_PARK = 250         # 公園（變體／都市計畫：安穩＋誘發村落）
COST_ATTRACT = 1000     # 誘致活動（定本 1000 億；當回合人口更易增）
# 空港：目錄費用為「?」（島あげます交通設施）。本機採箱庭2／變體常見區間估算：
# 高於港灣(800)／神社(800)、近防衛(1000)、遠低於紀念碑(9999) → 1500。
COST_AIRPORT = 1500     # 空港（交通／觀光樞紐色塊；平地）
# ロケット基地：目錄／變體常為「?」或紀念碑附屬台。本機估算：
# 高於空港(1500)、近究想「宇宙衛星建設」2000、遠低於紀念碑(9999) → 2000。
COST_ROCKET_BASE = 2000  # ロケット基地（平地色塊；解鎖衛星發射）
# 發射：箱庭諸島2 Ex「觀測衛星」800（需基地）；本機同額發射指令。
COST_ROCKET_LAUNCH = 800  # 觀測衛星發射（不推進回合；需 ≥1 ロケット基地）
# 酒店：目錄「海之家／民宿／度假村」費用為「?」。本機估算：
# 高於公園(250)／超市(300)、低於神社(800)／港灣(800) → 600。
COST_HOTEL = 600  # 酒店（住宿觀光色塊；平地）
# 賭場：目錄「賭場／觀光名所」「遊樂園」費用為「?」。本機採賭場色塊：
# 高於酒店(600)／神社(800)、低於空港(1500)／ロケット(2000) → 1100。
COST_CASINO = 1100  # 賭場（娛樂觀光色塊；平地；依人口加碼收入）
# 大學：目錄「大學」費用為「?」（島あげます發展設施）。本機估算：
# 高於酒店(600)、低於神社(800)／港灣(800) → 700。
COST_UNIVERSITY = 700  # 大學（教育／研究色塊；平地；下一科技折扣）
# 研究所：目錄「研究所」費用為「?」。本機估算：
# 高於神社(800)、低於賭場(1100)／空港(1500) → 950。
COST_RESEARCH_LAB = 950  # 研究所（研究色塊；平地；輕量減災）
# 養殖場：目錄「養殖場 — 淺灘產糧」（變體常見）。本機估算：
# 高於防波堤(200)、同超市(300) → 300。
COST_AQUAFARM = 300  # 養殖場（淺灘色塊；被動產糧）
# 遊樂園：目錄「遊樂園／觀光名所」費用為「?」。本機估算：
# 介於賭場(1100)與空港(1500) → 1300（大型觀光設施）。
COST_AMUSEMENT_PARK = 1300  # 遊樂園（觀光色塊；平地；依人口收入）
# 發電廠：目錄「發電廠 — 電力／稅收上限相關」（SE）。本機估算：
# 介於酒店(600)與大學(700) → 650；供電給工場加產。
COST_POWER_PLANT = 650  # 發電廠（電力色塊；平地；被動產資＋工場加產）
# 海底基地：定本同飛彈基地功能，建在深海（非淺灘／油田）；觀光者眼中為海.
COST_UNDERSEA_BASE = 8000  # 海底基地（定本 8000 億）

# Forest tree stock (catalog 木 100～20000；+100／回合；新植林 100).
TREE_MIN = 100
TREE_MAX = 20000
TREE_GROWTH_PER_TURN = 100
# Timber instant-sale: 100 本 ≈ 5 億；不入庫.
TIMBER_LOT = 100
FUNDS_PER_TIMBER_LOT = 5

# Food export (定本 10000 噸≈10 億；本機短局縮為 100 噸≈5 資金).
# 需島上有港灣或造船所；不推進回合.
FOOD_EXPORT_LOT = 100
FUNDS_PER_FOOD_LOT = 5

# Soft funds cap (定本約 9999 億捨棄)；有銀行則溢出進存款緩衝.
FUNDS_SOFT_CAP = 9999
BANK_TRANSFER_LOT = 100  # 手動存／提一批
# 超市買糧：比貿易輸出略貴（防無限套利；100 噸≈8 資金）.
FOOD_BUY_LOT = 100
FUNDS_PER_FOOD_BUY = 8

# Defense / missile-base interaction stubs (hex radius; catalog 周圍 2).
DEFENSE_RADIUS = 2
DEFENSE_SPAWN_FACTOR = 0.25   # spawn chance × this when any land near a defense
MILITARY_SPAWN_FACTOR = 0.5   # 先發制人威嚇學說：怪物出現率減半
DEFENSE_STOMP_SAVE_CHANCE = 0.65  # near defense: chance stomp skips building/terrain wipe

# Placeable building kinds on 平地（港灣／造船所另須臨海）.
PLACEABLE_BUILDINGS = frozenset(
    {
        "farm",
        "factory",
        "quarry",
        "defense",
        "missile_base",
        "harbor",
        "shipyard",
        "breakwater",
        "monument",
        "bank",
        "supermarket",
        "shrine",
        "park",
        "airport",
        "rocket_base",
        "hotel",
        "casino",
        "university",
        "research_lab",
        "aquafarm",
        "amusement_park",
        "power_plant",

        "undersea_base",
        "decoy",

    }
)
COASTAL_BUILDINGS = frozenset({"harbor", "shipyard", "breakwater"})
# Catalog: 採掘場僅能整備在山上（含溫泉山）.
MOUNTAIN_ONLY_BUILDINGS = frozenset({"quarry"})
# 山與溫泉山同一族：採掘場、島分數、整地→荒地.
MOUNTAIN_FAMILY = frozenset({"mountain", "onsen_mountain"})
# 建築目錄可見，但永遠不可點選建造.
HARD_LOCKED_BUILDINGS = frozenset({"onsen_village"})
# 後期建築：只由方針在長期執行中長出來，不進建造抽屜，也不可手動放置.
SPAWN_ONLY_BUILDINGS = frozenset(
    {
        "botanical_garden",
        "observatory",
        "grand_temple",
        "market",
        "academy",
        "seawall",
        "dockyard",
        "barracks",
        "zoo",
        "opera_house",
        "radio_tower",
        "customs_house",
        "arsenal",
        "floodgate",
        "industrial_park",
        "watchtower",
        "pilgrim_hall",
        "clinic",
        "bathhouse",
        "nursery",
        "bell_tower",
        "tide_gate",
        "solar_farm",
        "metro",
        "sky_port",
        "granary",
        "lighthouse",
        "archive",
        "seed_vault",
        "wharf_office",
        "study_hall",
    }
)
# Catalog（變體）: 養殖場只能建在淺灘.
SHALLOW_ONLY_BUILDINGS = frozenset({"aquafarm"})
# Catalog: 海底基地只能建在深海（非淺灘／油田）.
SEA_ONLY_BUILDINGS = frozenset({"undersea_base"})
# Catalog: 紀念碑抗怪獸踩踏、抑火災如森（鄰居減火）.
MONSTER_PROOF_BUILDINGS = frozenset({"monument"})
# Island unlock chains (建築抽屜硬鎖). Invent only when catalog/rules imply.
# shipyard after harbor; missile_base after defense. Terrain placement
# (山／淺灘／臨海) stays in can_place_building, not here.
BUILDING_UNLOCK_PREREQS: Dict[str, Tuple[str, str]] = {
    "shipyard": ("harbor", "需要港灣"),
    "missile_base": ("defense", "需要防衛設施"),
}
# Water-like terrains (海嘯鄰接／臨海判定；油田算海域).
WATER_TERRAINS = frozenset({"sea", "shallow", "oilfield"})

# Island score weights (local ranking stub; 順位／國威簡易統計).
SCORE_PER_POP = 1
SCORE_PER_LAND = 10
SCORE_PER_MONUMENT = 2000
SCORE_PER_FARM = 20
SCORE_PER_FACTORY = 50
SCORE_PER_QUARRY = 70
SCORE_PER_MOUNTAIN = 15
SCORE_PER_HARBOR = 80
SCORE_PER_SHIPYARD = 60
SCORE_PER_BREAKWATER = 50
SCORE_PER_OILFIELD = 120
SCORE_PER_DEFENSE = 40
SCORE_PER_MISSILE_BASE = 30

SCORE_PER_UNDERSEA_BASE = 500  # 深海軍事：遠高於陸上飛彈基地（費用 8000）
SCORE_PER_DECOY = 5  # 紙糊：嚇阻用，分數極低（遠低於真防衛）

SCORE_PER_BANK = 90
SCORE_PER_SUPERMARKET = 40
SCORE_PER_SHRINE = 800
SCORE_PER_PARK = 150
SCORE_PER_AIRPORT = 500  # 交通設施：島分數權重高於港灣
SCORE_PER_ROCKET_BASE = 400  # 宇宙設施：略低於空港
SCORE_PER_SATELLITE = 300  # 在軌觀測衛星（發射後）
SCORE_PER_HOTEL = 200  # 住宿觀光：低於空港／賭場
SCORE_PER_CASINO = 320  # 娛樂觀光：介於公園與空港之間
SCORE_PER_UNIVERSITY = 280  # 教育設施：介於酒店與賭場
SCORE_PER_RESEARCH_LAB = 380  # 研究設施：介於賭場與ロケット
SCORE_PER_AQUAFARM = 60  # 淺灘養殖：介於超市(40)與港灣(80)
SCORE_PER_AMUSEMENT_PARK = 350  # 大型觀光名所：介於賭場與空港
SCORE_PER_POWER_PLANT = 130  # 電力設施：同油田量級（基礎建設）
SCORE_PER_VILLAGE = 30
SCORE_PER_TOWN = 80
SCORE_PER_CITY = 150
SCORE_FUNDS_DIV = 20
SCORE_FOOD_DIV = 10
# 綜合評分 from 島嶼總資產. No separate asset total is stored, so the
# number is island_score(). Floors are highest first; below the last is E.
ASSET_GRADE_FLOORS = (
    (10000, "S"),
    (4000, "A"),
    (1500, "B"),
    (600, "C"),
    (200, "D"),
)
# Soft happiness／安穩：每座紀念碑／神社／公園餵飽時人口成長加成（輕量）.
HAPPINESS_POP_PER_MONUMENT = 5
HAPPINESS_POP_PER_SHRINE = 8
HAPPINESS_POP_PER_PARK = 6
# 公園鄰格提高平地→村機率（都市計畫 stub）.
PARK_SETTLEMENT_SPAWN_BONUS = 0.15
# 誘致活動：下一次 next_turn 餵飽時額外人頭.
ATTRACT_POP_BONUS = 40
# 空港＋誘致：有空港時誘致再加人口（觀光 inbound stub）.
ATTRACT_AIRPORT_EXTRA = 20
# 空港觀光收入（每座／回合；再依人口加碼）與訪客留言小費.
TOURISM_FUNDS_BASE = 12
TOURISM_FUNDS_PER_100_POP = 3
VISITOR_TIP_FUNDS = 20  # 留言板小費（需 ≥1 空港或酒店）
# 酒店住宿觀光收入（每座／回合；再依人口加碼；低於空港）.
HOTEL_TOURISM_BASE = 8
HOTEL_TOURISM_PER_100_POP = 2
# 賭場娛樂觀光收入（每座／回合；再依人口加碼；高於酒店）.
CASINO_TOURISM_BASE = 18
CASINO_TOURISM_PER_100_POP = 5
# 觀測衛星：地震／海嘯／噴火機率 × 此係數（Ex 約 1/4；本機同量級）.
SATELLITE_DISASTER_FACTOR = 0.25
# 大學研究 buff：有 ≥1 大學時觀測衛星發射折扣（科技 stub；發射 800→600）.
UNIVERSITY_TECH_DISCOUNT = 200
# 研究所減災：地震／海嘯／噴火機率 × 此係數（輕於衛星 0.25；可與衛星疊乘）.
RESEARCH_LAB_DISASTER_FACTOR = 0.7
# 養殖場：淺灘被動產糧（變體「淺灘產糧」；無勞動；短局約農場 1/3 產能）.
FOOD_PER_AQUAFARM = 30
# 發電廠：被動產資（電力稅收 stub）＋供電工場加產.
FUNDS_PER_POWER_PLANT = 15
POWER_FACTORY_BONUS = 0.2  # 有 ≥1 發電廠時工場產出 ×(1+此值)
# 遊樂園觀光收入（每座／回合；依人口加碼；高於賭場——大型觀光名所）.
AMUSEMENT_TOURISM_BASE = 25
AMUSEMENT_TOURISM_PER_100_POP = 6
# 遊樂園安穩：餵飽時輕量人口成長加成（介於公園 6 與神社 8 之間的娛樂設施）.
HAPPINESS_POP_PER_AMUSEMENT = 5

# Turn yields (simplified short loop; not server-accurate).
FOOD_PER_FARM = 100     # ~100 人農場 → 100 噸／回合
FUNDS_PER_FACTORY = 10   # catalog ~1 億／千人；本機短局用 ×10 回饋
FUNDS_PER_QUARRY = 8    # catalog 採掘場產資；本機短局略低於工場
FUNDS_PER_OILFIELD = 50  # catalog 海底油田約千億級；本機短局被動產資
FOOD_PER_500_POP = 100  # 人口每 500 人／回合耗約 100 噸
FOOD_PER_500_POP_GROUP = 500  # the band width that costs FOOD_PER_500_POP
MIN_FOOD_NEED = 20      # 小島 soft floor
# 海上掘削發現油田機率（定本約 1%/次×數量；短局提高可玩性）.
OIL_DISCOVER_CHANCE = 0.55
OIL_DEPLETION_CHANCE = 0.08  # 油田枯竭→海

# Labor slots (catalog: 農場優先填滿；工場／採掘場分剩餘人口).
LABOR_PER_FARM = 100
LABOR_PER_FACTORY = 1000
LABOR_PER_QUARRY = 500   # catalog 初雇約 5 千；短局縮為 500

START_FUNDS = 1000
START_FOOD = 500
START_POP = 100

# Monster event thresholds (local short loop — catalog ~人口 10 萬 scaled down).
MONSTER_MIN_POP = 150
MONSTER_MIN_TURN = 3
MONSTER_BASE_CHANCE = 0.12
MONSTER_CHANCE_PER_LAND = 0.01
MONSTER_MAX_CHANCE = 0.45
MONSTER_REWARD = 30     # 殘骸換資金 stub
MAX_MONSTERS = 1        # v1: one color-block 怪獸 at a time


def _monster_gates() -> Tuple[int, int]:
    """(min_turn, min_pop) before any monster may appear.

    The earliest gate across the ``monsters`` rows, so adding a late monster
    never delays the first appearance; falls back to the module defaults when
    the SQL cannot be read.
    """
    try:
        from .simdb import monster_rows

        rows = list(monster_rows())
    except Exception:  # noqa: BLE001 - a missing SQL must not stop the sim
        return MONSTER_MIN_TURN, MONSTER_MIN_POP
    if not rows:
        return MONSTER_MIN_TURN, MONSTER_MIN_POP
    natural = [row for row in rows if int(row["spawn_weight"]) > 0]
    if not natural:
        return MONSTER_MIN_TURN, MONSTER_MIN_POP
    return (
        min(int(row["min_turn"]) for row in natural),
        min(int(row["min_pop"]) for row in natural),
    )

# Settlement evolution (catalog 村／町／都市 as buildings; pop thresholds scaled).
# Catalog: 平地 near farm/settlement → 村 ~20%/turn; 村→町@3000, 町→都市@10000.
# Not placeable from the build menu — spawn／upgrade only (cost 0).
SETTLEMENT_SPAWN_CHANCE = 0.20
VILLAGE_TO_TOWN_POP = 300    # simplified (catalog ~3000)
TOWN_TO_CITY_POP = 1000      # simplified (catalog ~10000)
COST_VILLAGE = 0
COST_TOWN = 0
COST_CITY = 0

# Disaster stubs (per-candidate cell chance; forest neighbors mitigate fire/typhoon).
FIRE_BASE_CHANCE = 0.08
TYPHOON_BASE_CHANCE = 0.06
QUAKE_BASE_CHANCE = 0.05
VOLCANO_BASE_CHANCE = 0.04  # 噴火：隨機陸格→山（可整備採掘場）
# 溫泉山異變：普通山每回合小機率變成溫泉山。不改火災／地震／海嘯／飛彈；
# 衛星與研究所的減災係數不套用在這條。
ONSEN_MOUNTAIN_CHANCE = 0.02
TSUNAMI_BASE_CHANCE = 0.04  # 海嘯：臨海設施→荒地
# 天氣、隕石、地盤沈下、埋藏金、礦脈、飢荒毀損、友好貿易、寶船、海賊、豐漁。
# 測試把火災與海嘯一起關掉時，這些事件也停，舊的靜音回合維持原樣。
ISLAND_EVENTS_ENABLED = True
TSUNAMI_PER_SEA_NEIGHBOR = 0.03  # 鄰海域越多越危險
FOREST_FIRE_FACTOR = 0.25     # any adjacent 森 → fire chance × this
FOREST_TYPHOON_FACTOR = 0.35  # any adjacent 森 → typhoon chance × this
BREAKWATER_TSUNAMI_FACTOR = 0.25  # adjacent 防波堤 → tsunami chance × this

# Terrain kinds — map paints flat top textures (dirt／grass／海／淺灘／油田／彈坑) via tiles.py;
# ``color`` remains fallback / tint basis. Opening map: 中央 7 泥／草,
# coastal 淺灘 ring, rest 海 (deep).
TERRAIN = {
    "sea": {"label": "海", "color": (28, 72, 140), "land": False},
    "shallow": {"label": "淺灘", "color": (72, 168, 176), "land": False},
    "oilfield": {"label": "海底油田", "color": (48, 52, 58), "land": False},
    "dirt": {"label": "荒地", "color": (139, 90, 43), "land": True},
    # 飛彈落空於空的荒地／平地留下的圓坑（扁平頂面；整地→平地）。
    "crater": {"label": "彈坑", "color": (92, 72, 52), "land": True},
    "grass": {"label": "平地", "color": (74, 143, 60), "land": True},
    "forest": {"label": "森", "color": (36, 96, 48), "land": True},
    "mountain": {"label": "山", "color": (110, 100, 88), "land": True},
    # 山系異變（地面仍是山格；可見高度是 sprites/onsen_mountain.png）.
    "onsen_mountain": {"label": "溫泉山", "color": (118, 104, 90), "land": True},
}

# Buildings as solid color blocks on 平地（採掘場在山上）.
# 村／町／都市：住居建築（非地形）；走建築貼圖路徑（EW+S、可出北尖、無菱形 clip）；
# 由演進生成／升級，不進 PLACEABLE_BUILDINGS。
BUILDINGS = {
    None: {"label": "（無）", "color": None, "cost": 0},
    "farm": {"label": "農場", "color": (210, 190, 60), "cost": COST_FARM},
    "factory": {"label": "工場", "color": (120, 120, 130), "cost": COST_FACTORY},
        # tall=True：適合直式美術（如 quarry.png 山體）；繪製時一律 EW+S 對齊且可超出北尖
    "quarry": {
        "label": "採掘場",
        "color": (150, 110, 70),
        "cost": COST_QUARRY,
        "tall": True,
    },
    # 居住建築（演進生成；用戶 PNG 走建築對齊，非地形頂面）
    "village": {
        "label": "村",
        "color": (186, 150, 96),
        "cost": COST_VILLAGE,
        "tall": True,
    },
    "town": {
        "label": "町",
        "color": (168, 118, 72),
        "cost": COST_TOWN,
        "tall": True,
    },
    "city": {
        "label": "都市",
        "color": (128, 96, 110),
        "cost": COST_CITY,
        "tall": True,
    },
    # 軍事色塊佔位（定本費用；美術後補）
    "defense": {"label": "防衛設施", "color": (48, 88, 160), "cost": COST_DEFENSE},
    "missile_base": {"label": "飛彈基地", "color": (160, 72, 48), "cost": COST_MISSILE_BASE},

    # 深海軍事色塊：略深藍於海面，觀光模式隱藏成海.
    "undersea_base": {
        "label": "海底基地",
        "color": (18, 48, 92),
        "cost": COST_UNDERSEA_BASE,
    },
    # 紙糊假設施：色調接近防衛（嚇阻）；島主可辨；觀光畫面偽裝成防衛
    "decoy": {
        "label": "紙糊假設施",
        "color": (96, 128, 176),
        "cost": COST_DECOY,
    },
    # 港灣／造船所／防波堤色塊（臨海；美術後補）
    "harbor": {"label": "港灣", "color": (40, 140, 168), "cost": COST_HARBOR},
    "shipyard": {"label": "造船所", "color": (56, 72, 112), "cost": COST_SHIPYARD},
    "breakwater": {"label": "防波堤", "color": (128, 138, 152), "cost": COST_BREAKWATER},
    # 紀念碑色塊（定本國威；美術後補；塔狀美術可向上超出北尖）
    "monument": {
        "label": "紀念碑",
        "color": (168, 140, 72),
        "cost": COST_MONUMENT,
        "tall": True,
    },
    # 變體民生／信仰色塊（銀行緩衝／超市買糧／神社分數；美術後補）
    "bank": {"label": "銀行", "color": (72, 120, 168), "cost": COST_BANK},
    "supermarket": {"label": "超市", "color": (200, 100, 80), "cost": COST_SUPERMARKET},
    "shrine": {"label": "神社", "color": (180, 60, 70), "cost": COST_SHRINE},
    # 都市計畫色塊（公園：安穩／生村；美術後補）
    "park": {"label": "公園", "color": (72, 168, 96), "cost": COST_PARK},
    # 交通／觀光色塊（空港：分數＋觀光收入／訪客小費；美術後補）
    "airport": {"label": "空港", "color": (88, 148, 200), "cost": COST_AIRPORT},
    # 宇宙色塊（ロケット基地：解鎖觀測衛星發射；美術後補；立體火箭可超出北尖）
    "rocket_base": {
        "label": "ロケット基地",
        "color": (64, 108, 128),
        "cost": COST_ROCKET_BASE,
        "tall": True,
    },
    # 住宿／娛樂觀光色塊（酒店・賭場：分數＋回合觀光收入；美術後補）
    "hotel": {"label": "酒店", "color": (196, 128, 88), "cost": COST_HOTEL},
    "casino": {"label": "賭場", "color": (168, 72, 96), "cost": COST_CASINO},
    # 教育／研究色塊（大學・研究所：分數＋科技折扣／輕量減災；美術後補）
    "university": {
        "label": "大學",
        "color": (56, 100, 148),
        "cost": COST_UNIVERSITY,
    },
    "research_lab": {
        "label": "研究所",
        "color": (72, 132, 108),
        "cost": COST_RESEARCH_LAB,
    },
    # 淺灘養殖色塊（變體：淺灘產糧；美術後補）
    "aquafarm": {
        "label": "養殖場",
        "color": (96, 178, 190),
        "cost": COST_AQUAFARM,
    },
    # 大型觀光色塊（變體：遊樂園依人口產收入；美術後補）
    "amusement_park": {
        "label": "遊樂園",
        "color": (230, 100, 140),
        "cost": COST_AMUSEMENT_PARK,
    },
    # 電力色塊（SE：發電廠供電／稅收 stub；美術後補）
    "power_plant": {
        "label": "發電廠",
        "color": (110, 190, 230),
        "cost": COST_POWER_PLANT,
    },
    # 溫泉村：不可直接建設（費用 0）。溫泉山旁的平地自然出現；與村同族
    # （島分數、以及鄰格可再長出村）。貼圖走建築路徑。
    "onsen_village": {
        "label": "溫泉村",
        "color": (186, 140, 108),
        "cost": 0,
        "tall": True,
    },
    # 後期建築：只能由方針在長期執行中長出來，不進建造抽屜（見
    # SPAWN_ONLY_BUILDINGS）。門檻是人口、回合、資金或陸地格數。
    "botanical_garden": {
        "label": "植物園",
        "color": (58, 138, 92),
        "cost": 0,
    },
    "observatory": {
        "label": "天文台",
        "color": (78, 84, 128),
        "cost": 0,
        "tall": True,
    },
    "grand_temple": {
        "label": "大神殿",
        "color": (168, 62, 58),
        "cost": 0,
        "tall": True,
    },
    "market": {
        "label": "中央市場",
        "color": (206, 150, 62),
        "cost": 0,
    },
    "academy": {
        "label": "研究院",
        "color": (62, 112, 168),
        "cost": 0,
        "tall": True,
    },
    "seawall": {
        "label": "海堤",
        "color": (104, 126, 136),
        "cost": 0,
    },
    "dockyard": {
        "label": "大船塢",
        "color": (48, 92, 128),
        "cost": 0,
    },
    "barracks": {
        "label": "駐屯地",
        "color": (110, 106, 62),
        "cost": 0,
    },
    # 第二層後期建築：要等上面那些先出現，所以發現時間再往後推。
    "zoo": {
        "label": "動物園",
        "color": (150, 118, 66),
        "cost": 0,
    },
    "opera_house": {
        "label": "歌劇院",
        "color": (140, 78, 120),
        "cost": 0,
        "tall": True,
    },
    "radio_tower": {
        "label": "電波塔",
        "color": (86, 140, 132),
        "cost": 0,
        "tall": True,
    },
    "customs_house": {
        "label": "稅關",
        "color": (118, 104, 84),
        "cost": 0,
    },
    "arsenal": {
        "label": "兵工廠",
        "color": (96, 84, 72),
        "cost": 0,
    },
    "floodgate": {
        "label": "水門",
        "color": (74, 118, 150),
        "cost": 0,
    },
    "industrial_park": {
        "label": "工業團地",
        "color": (128, 116, 96),
        "cost": 0,
    },
    "watchtower": {
        "label": "望樓",
        "color": (122, 108, 88),
        "cost": 0,
        "tall": True,
    },
    "pilgrim_hall": {
        "label": "參拜會館",
        "color": (176, 108, 84),
        "cost": 0,
    },
    "clinic": {
        "label": "診療所",
        "color": (206, 214, 218),
        "cost": 0,
    },
    "bathhouse": {
        "label": "澡堂",
        "color": (168, 148, 128),
        "cost": 0,
    },
    "nursery": {
        "label": "育兒所",
        "color": (214, 176, 168),
        "cost": 0,
    },
    "bell_tower": {
        "label": "鐘樓",
        "color": (156, 132, 96),
        "cost": 0,
        "tall": True,
    },
    "tide_gate": {
        "label": "潮門",
        "color": (84, 132, 142),
        "cost": 0,
    },
    # 第三層：最晚出現的一批，要等第二層的先在島上。
    "solar_farm": {
        "label": "太陽能農場",
        "color": (196, 186, 74),
        "cost": 0,
    },
    "metro": {
        "label": "地下鐵",
        "color": (96, 100, 112),
        "cost": 0,
    },
    "sky_port": {
        "label": "空中港",
        "color": (120, 172, 208),
        "cost": 0,
        "tall": True,
    },
    # 第四層：一週之內對得上軸才長得出來。
    "granary": {
        "label": "社倉",
        "color": (176, 142, 64),
        "cost": 0,
    },
    "lighthouse": {
        "label": "燈塔",
        "color": (232, 220, 140),
        "cost": 0,
        "tall": True,
    },
    "archive": {
        "label": "文書館",
        "color": (92, 78, 118),
        "cost": 0,
    },
    "seed_vault": {
        "label": "種子庫",
        "color": (88, 124, 72),
        "cost": 0,
    },
    "wharf_office": {
        "label": "埠頭事務所",
        "color": (64, 108, 148),
        "cost": 0,
    },
    "study_hall": {
        "label": "講堂",
        "color": (148, 112, 72),
        "cost": 0,
    },
}

# Monsters as solid color-block placeholders (squares on map; art later).
# These entries are the fallback for a tree whose SQL cannot be read (and the
# key list ``user_art`` uses for filename slots). The live numbers — label,
# colour, glyph, HP, how far she wanders, how long she stays, and how hard she
# hits each meter — all come from ``monsters`` / ``monster_stomp_mods``.
MONSTERS = {
    "inora": {
        "label": "伊諾拉",
        "color": (70, 200, 90),  # 綠怪色塊
        "glyph": "square",
        "hp": 1,
    },
    "gleaner": {
        "label": "拾穗鬼",
        "color": (214, 168, 40),
        "glyph": "diamond",
        "hp": 1,
    },
    "wrecker": {
        "label": "拆屋魔",
        "color": (168, 92, 178),
        "glyph": "ring",
        "hp": 1,
    },
    "loiterer": {
        "label": "滯留靈",
        "color": (96, 148, 196),
        "glyph": "tri",
        "hp": 1,
    },
    "sanjira": {
        "label": "珊吉拉",
        "color": (200, 70, 70),
        "glyph": "ring",
        "hp": 2,
    },
    "dark_inora": {
        "label": "暗伊諾拉",
        "color": (40, 50, 90),
        "glyph": "square",
        "hp": 2,
    },
    "ghost_inora": {
        "label": "霧影伊諾拉",
        "color": (180, 190, 210),
        "glyph": "tri",
        "hp": 1,
    },
    "mecha_inora": {
        "label": "機巧伊諾拉",
        "color": (120, 120, 130),
        "glyph": "diamond",
        "hp": 2,
    },
}

# Back-compat aliases used by older scaffold call sites / tests.
LANDFILL_COST = COST_LANDFILL

Coord = Tuple[int, int]
LAND_TERRAINS = frozenset(k for k, v in TERRAIN.items() if v["land"])
SETTLEMENT_BUILDINGS = frozenset({"village", "town", "city"})
BUILDABLE = frozenset({"grass"})  # 平地 only（村／町／都市請先整地；採掘場除外）
# 17 covers both migrations that previously each claimed this number:
# legacy terrain village/town/city → grass + building (Cell.from_dict), and
# island profile player_name / created_at (missing values default on load).
# The policies list, secretary roster, research, and achievements are optional
# keys. Missing values stay empty or fall back to 艾莉絲, so this version
# does not move.
SAVE_VERSION = 17

# Older saves stored one of these. The string is kept, and it no longer
# changes any number. The live set is POLICY_SPECS.
_LEGACY_POLICIES = frozenset({"tourism", "green", "military"})

# Adopting or dropping a policy. The new one stays 實施中 for this many
# turns, then becomes 生效中. A pending row still occupies a slot.
POLICY_SWAP_COST = 20
POLICY_LEAD_TURNS = 2

# id → label and modifiers. Missing keys are 0. spawn is a multiplier on
# the real monster chance (missing means ×1). Only 生效中 rows apply.
POLICY_SPECS: Dict[str, Dict[str, Any]] = {
    "ration": {
        "label": "緊急糧食配給制",
        "food": 10,
        "people": -2,
        "crime": 2,
    },
    "intensive": {
        "label": "集約化農業扶持",
        "food": 14,
        "funds": -6,
        "green": -2,
        "water": 2,
    },
    "immigration": {
        "label": "對外開放移民",
        "people": 8,
        "unemployment": 3,
        "crime": 1,
        "funds": 4,
    },
    "freeport": {
        "label": "自由貿易免稅港",
        "funds": 14,
        "unemployment": -2,
        "crime": 3,
        "air": 2,
    },
    "industry": {
        "label": "重工業衝刺指令",
        "funds": 10,
        "air": 5,
        "water": 3,
        "green": -4,
        "unemployment": -3,
    },
    "austerity": {
        "label": "財政緊縮政策",
        "funds": 6,
        "people": -4,
        "unemployment": 4,
        "crime": 1,
    },
    "green_isle": {
        "label": "綠色島嶼宣言",
        "air": -4,
        "water": -4,
        "green": 5,
        "funds": -8,
        "disaster": -2,
    },
    "seawall": {
        "label": "全面海防加固令",
        "disaster": -5,
        "funds": -6,
        "defense": 3,
    },
    "martial": {
        "label": "防空戰備戒嚴",
        "defense": 5,
        "spawn": 0.7,
        "people": -2,
        "crime": -2,
        "funds": -5,
    },
    "lure": {
        "label": "怪獸誘捕與引流協議",
        "spawn": 1.5,
        "funds": 8,
        "people": -3,
        "defense": -1,
    },
    "deter": {
        "label": "先發制人威嚇學說",
        "spawn": MILITARY_SPAWN_FACTOR,
        "defense": 4,
        "funds": -10,
        "disaster": 1,
    },
}
POLICY_GROUPS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("糧食與民生方針", ("ration", "intensive", "immigration")),
    ("工商與經濟方針", ("freeport", "industry", "austerity")),
    ("環保與災害方針", ("green_isle", "seawall")),
    ("國防與對外戰備方針", ("martial", "lure", "deter")),
)
POLICY_MODIFIER_LABELS: Tuple[Tuple[str, str], ...] = (
    ("funds", "資金收支"),
    ("food", "糧食收支"),
    ("people", "人口變化"),
    ("air", "空氣污染"),
    ("water", "水源污染"),
    ("disaster", "天災機會率"),
    ("unemployment", "失業率"),
    ("crime", "犯罪率"),
    ("green", "綠化率"),
    ("defense", "防衛評級"),
)


def policy_effect_text(pid: str) -> str:
    """One line of the numbers this policy moves once it is 生效中."""
    spec = POLICY_SPECS[pid]
    parts: List[str] = []
    for key, label in POLICY_MODIFIER_LABELS:
        value = int(spec.get(key, 0))
        if not value:
            continue
        sign = f"+{value}" if value > 0 else str(value)
        parts.append(f"{label} {sign}")
    spawn = spec.get("spawn")
    if spawn is not None and float(spawn) != 1.0:
        parts.append(f"怪物出現率 ×{float(spawn):g}")
    return "，".join(parts)


def _parse_policy_orders(raw: Any) -> List[Tuple[str, int]]:
    """Saved rows are {id, turns}. Unknown ids drop out. Turns stay in 0..lead."""
    out: List[Tuple[str, int]] = []
    if not isinstance(raw, list):
        return out
    seen = set()
    for item in raw:
        if isinstance(item, dict):
            pid = str(item.get("id") or "")
            turns = item.get("turns", 0)
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            pid = str(item[0])
            turns = item[1]
        else:
            continue
        if pid not in POLICY_SPECS or pid in seen:
            continue
        try:
            turns_i = int(turns)
        except (TypeError, ValueError):
            turns_i = 0
        turns_i = max(0, min(POLICY_LEAD_TURNS, turns_i))
        out.append((pid, turns_i))
        seen.add(pid)
    return out


# On-duty secretary. The old flat +2 is gone; Alice's upkeep is the funds
# number a new island shows. A future 2D animated portrait replaces the
# pixel placeholder in the dialog.
SECRETARY_SWITCH_COST = 50
SECRETARY_EXPAND_COST = 500
SECRETARY_SLOT_START = 3
SECRETARY_SLOT_CAP = 12
SECRETARY_INTERVIEW_COST = 300
SECRETARY_HEADHUNT_COST = 1500
SECRETARY_TEN_COST = 13500  # ten headhunts at 9 折
SECRETARY_FOOD_PERCENT = 10
SECRETARY_FOOD_FLOOR = 2  # 沒有產量時，農務指導仍讓糧食收支移動
SECRETARY_LEVEL_TURNS = 3
SECRETARY_LEVEL_CAP = 5
GREENHOUSE_FOOD = 8  # 沒有寒冬結算，溫室完成後的實際糧食加成
RESEARCH_DRONE = "drone"
RESEARCH_GREENHOUSE = "greenhouse"
RESEARCH_LURE = "lure_lab"
RESEARCH_TURNS = {
    RESEARCH_DRONE: 3,
    RESEARCH_GREENHOUSE: 3,
    RESEARCH_LURE: 1,
}
# template id → card. spawn is the radar multiplier. efficiency is percent
# of this turn's positive funds yield. upkeep is deducted every turn.
SECRETARY_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "alice": {
        "name": "艾莉絲",
        "title": "災害防務特務",
        "rarity": "SR",
        "perks": ("radar", "farming"),
        "upkeep": 15,
        "efficiency": 8,
        "spawn": 0.8,
    },
    "hilda": {
        "name": "希爾達",
        "title": "極致精英",
        "rarity": "SSR",
        "perks": ("radar", "efficiency"),
        "upkeep": 25,
        "efficiency": 12,
        "spawn": 0.7,
    },
    "mark": {
        "name": "馬克",
        "title": "專業人才",
        "rarity": "SR",
        "perks": ("efficiency",),
        "upkeep": 12,
        "efficiency": 10,
        "spawn": 1.0,
    },
    "xiao": {
        "name": "小莎",
        "title": "實習人員",
        "rarity": "R",
        "perks": ("farming",),
        "upkeep": 5,
        "efficiency": 0,
        "spawn": 1.0,
    },
    "chris": {
        "name": "克里斯",
        "title": "生態研究員",
        "rarity": "SR",
        "perks": ("radar",),
        "upkeep": 10,
        "efficiency": 0,
        "spawn": 0.9,
    },
}
# Starter funds modifier. Kept so older call sites can name the Alice upkeep.
SECRETARY_INCOME = -int(SECRETARY_TEMPLATES["alice"]["upkeep"])
ROSTER_FULL_TEXT = "秘書宿舍空間不足，請先擴充。"


def secretary_result_line(template: str, rarity: str) -> str:
    """Recruit banner. The three published lines stay word for word."""
    if template == "hilda":
        return (
            "SSR【極致精英】獲得 SSR 秘書 [希爾達]！"
            "「這座島嶼的未來，由我為您導航。」"
        )
    if template == "mark":
        return (
            "SR【專業人才】獲得 SR 秘書 [馬克]！"
            "「隨時準備好為島主處理各項政務。」"
        )
    if template == "chris":
        return (
            "SR【專業人才】獲得 SR 秘書 [克里斯]！"
            "「怪獸的習性，交給我來追。」"
        )
    rank = "C" if rarity == "C" else "R"
    return (
        f"R/C【實習人員】獲得 {rank} 秘書 [小莎]！"
        "「會、會努力不給島上添麻煩的！」"
    )


@dataclass
class Secretary:
    id: str
    template: str
    level: int = 1
    duty: int = 0
    rarity: str = ""

    def spec(self) -> Dict[str, Any]:
        return SECRETARY_TEMPLATES.get(self.template) or SECRETARY_TEMPLATES["xiao"]

    def name(self) -> str:
        return str(self.spec()["name"])

    def title(self) -> str:
        return str(self.spec()["title"])

    def rarity_label(self) -> str:
        return self.rarity or str(self.spec()["rarity"])

    def perks(self) -> Tuple[str, ...]:
        raw = self.spec().get("perks") or ()
        return tuple(str(item) for item in raw)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "template": self.template,
            "level": int(self.level),
            "duty": int(self.duty),
            "rarity": self.rarity_label(),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> Optional["Secretary"]:
        if not isinstance(raw, dict):
            return None
        template = str(raw.get("template") or "")
        if template not in SECRETARY_TEMPLATES:
            return None
        try:
            level = int(raw.get("level") or 1)
        except (TypeError, ValueError):
            level = 1
        try:
            duty = int(raw.get("duty") or 0)
        except (TypeError, ValueError):
            duty = 0
        rarity = str(raw.get("rarity") or "")
        sid = str(raw.get("id") or "").strip() or uuid.uuid4().hex[:8]
        return cls(
            id=sid,
            template=template,
            level=max(1, min(SECRETARY_LEVEL_CAP, level)),
            duty=max(0, duty),
            rarity=rarity,
        )


def _parse_secretaries(raw: Any) -> List[Secretary]:
    if not isinstance(raw, list):
        return []
    out: List[Secretary] = []
    seen = set()
    for item in raw:
        sec = Secretary.from_dict(item)
        if sec is None or sec.id in seen:
            continue
        out.append(sec)
        seen.add(sec.id)
    return out


def _parse_research(raw: Any) -> Dict[str, int]:
    out = {RESEARCH_DRONE: -1, RESEARCH_GREENHOUSE: -1, RESEARCH_LURE: -1}
    if not isinstance(raw, dict):
        return out
    for key in out:
        if key not in raw:
            continue
        try:
            value = int(raw[key])
        except (TypeError, ValueError):
            value = -1
        out[key] = value if value >= 0 else -1
    return out
# id, label, one-time score. 溫泉開村 also unlocks placing 溫泉村.
ACHIEVEMENTS = (
    ("first_village", "初村", 40),
    ("pop_town", "人口成町", 40),
    ("onsen_village", "溫泉開村", 60),
    ("tenth_turn", "十日", 30),
)
ACHIEVEMENT_INCOME_EACH = 1
ACHIEVEMENT_IDS = frozenset(item[0] for item in ACHIEVEMENTS)
_ACHIEVEMENT_BY_ID = {item[0]: item for item in ACHIEVEMENTS}


def _sql_achievement_rows() -> list:
    """Rows from advisor_content.sql. Empty until the SQL layer is loaded."""
    try:
        from .simdb import achievement_rows
    except Exception:  # pragma: no cover — SQL layer absent in a bare checkout
        return []
    try:
        return list(achievement_rows())
    except Exception:  # pragma: no cover — table missing from an older SQL file
        return []


def all_achievement_ids() -> frozenset:
    """Every achievement id a save may hold: the four original plus SQL rows."""
    return frozenset(
        set(ACHIEVEMENT_IDS) | {str(row["id"]) for row in _sql_achievement_rows()}
    )


def asset_grade(assets: int) -> str:
    """Letter grade for an asset total. S is highest."""
    value = int(assets)
    for floor, letter in ASSET_GRADE_FLOORS:
        if value >= floor:
            return letter
    return "E"


def timber_funds(trees: int) -> int:
    """Instant-sale funds for a tree stock (catalog 100本≈5億；floor lots)."""
    if trees <= 0:
        return 0
    return (int(trees) // TIMBER_LOT) * FUNDS_PER_TIMBER_LOT


def food_export_funds(lots: int) -> int:
    """Funds gained for exporting ``lots`` food batches."""
    return max(0, int(lots)) * FUNDS_PER_FOOD_LOT


def food_buy_cost(lots: int) -> int:
    """Funds spent buying ``lots`` supermarket food batches."""
    return max(0, int(lots)) * FUNDS_PER_FOOD_BUY


def tourism_funds(
    airports: int,
    population: int,
    hotels: int = 0,
    casinos: int = 0,
    amusement_parks: int = 0,
) -> int:
    """Per-turn tourism income from 空港／酒店／賭場／遊樂園 (base + pop tier)."""
    pop = max(0, int(population))
    total = 0
    n_air = max(0, int(airports))
    if n_air > 0:
        pop_tier = (pop // 100) * TOURISM_FUNDS_PER_100_POP
        total += n_air * (TOURISM_FUNDS_BASE + pop_tier)
    n_hotel = max(0, int(hotels))
    if n_hotel > 0:
        pop_tier = (pop // 100) * HOTEL_TOURISM_PER_100_POP
        total += n_hotel * (HOTEL_TOURISM_BASE + pop_tier)
    n_casino = max(0, int(casinos))
    if n_casino > 0:
        pop_tier = (pop // 100) * CASINO_TOURISM_PER_100_POP
        total += n_casino * (CASINO_TOURISM_BASE + pop_tier)
    n_amuse = max(0, int(amusement_parks))
    if n_amuse > 0:
        pop_tier = (pop // 100) * AMUSEMENT_TOURISM_PER_100_POP
        total += n_amuse * (AMUSEMENT_TOURISM_BASE + pop_tier)
    return total


def clamp_trees(trees: int) -> int:
    return max(0, min(TREE_MAX, int(trees)))


def scaled_yield(full_yield: int, labor: int, slots: int) -> int:
    """Proportional production; full when labor fills all slots."""
    if slots <= 0 or full_yield <= 0 or labor <= 0:
        return 0
    return (int(full_yield) * int(labor)) // int(slots)


def assign_labor(
    population: int, farms: int, factories: int, quarries: int
) -> Tuple[int, int, int, int, int, int]:
    """Allocate workers: 農場 first, then 工場, then 採掘場.

    Returns (farm_labor, factory_labor, quarry_labor,
             farm_slots, factory_slots, quarry_slots).
    """
    farm_slots = max(0, int(farms)) * LABOR_PER_FARM
    factory_slots = max(0, int(factories)) * LABOR_PER_FACTORY
    quarry_slots = max(0, int(quarries)) * LABOR_PER_QUARRY
    avail = max(0, int(population))
    farm_labor = min(avail, farm_slots)
    avail -= farm_labor
    factory_labor = min(avail, factory_slots)
    avail -= factory_labor
    quarry_labor = min(avail, quarry_slots)
    return (
        farm_labor,
        factory_labor,
        quarry_labor,
        farm_slots,
        factory_slots,
        quarry_slots,
    )


def compute_island_score(
    *,
    population: int,
    funds: int,
    food: int,
    land: int,
    monuments: int,
    farms: int,
    factories: int,
    quarries: int,
    mountains: int,
    harbors: int,
    shipyards: int,
    breakwaters: int,
    oilfields: int,
    defenses: int,
    missile_bases: int,
    villages: int,
    towns: int,
    cities: int,
    banks: int = 0,
    supermarkets: int = 0,
    shrines: int = 0,
    parks: int = 0,
    airports: int = 0,
    rocket_bases: int = 0,
    hotels: int = 0,
    casinos: int = 0,
    universities: int = 0,
    research_labs: int = 0,
    aquafarms: int = 0,
    amusement_parks: int = 0,
    power_plants: int = 0,

    undersea_bases: int = 0,
    decoys: int = 0,

    satellite_active: bool = False,
    bank_deposit: int = 0,
) -> int:
    """簡易島分數（順位／國威 stub；紀念碑／神社／公園／空港／宇宙／觀光／研究權重大）."""
    liquid = max(0, int(funds)) + max(0, int(bank_deposit))
    return (
        max(0, int(population)) * SCORE_PER_POP
        + max(0, int(land)) * SCORE_PER_LAND
        + max(0, int(monuments)) * SCORE_PER_MONUMENT
        + max(0, int(farms)) * SCORE_PER_FARM
        + max(0, int(factories)) * SCORE_PER_FACTORY
        + max(0, int(quarries)) * SCORE_PER_QUARRY
        + max(0, int(mountains)) * SCORE_PER_MOUNTAIN
        + max(0, int(harbors)) * SCORE_PER_HARBOR
        + max(0, int(shipyards)) * SCORE_PER_SHIPYARD
        + max(0, int(breakwaters)) * SCORE_PER_BREAKWATER
        + max(0, int(oilfields)) * SCORE_PER_OILFIELD
        + max(0, int(defenses)) * SCORE_PER_DEFENSE
        + max(0, int(missile_bases)) * SCORE_PER_MISSILE_BASE

        + max(0, int(undersea_bases)) * SCORE_PER_UNDERSEA_BASE
        + max(0, int(decoys)) * SCORE_PER_DECOY

        + max(0, int(banks)) * SCORE_PER_BANK
        + max(0, int(supermarkets)) * SCORE_PER_SUPERMARKET
        + max(0, int(shrines)) * SCORE_PER_SHRINE
        + max(0, int(parks)) * SCORE_PER_PARK
        + max(0, int(airports)) * SCORE_PER_AIRPORT
        + max(0, int(rocket_bases)) * SCORE_PER_ROCKET_BASE
        + (SCORE_PER_SATELLITE if satellite_active else 0)
        + max(0, int(hotels)) * SCORE_PER_HOTEL
        + max(0, int(casinos)) * SCORE_PER_CASINO
        + max(0, int(universities)) * SCORE_PER_UNIVERSITY
        + max(0, int(research_labs)) * SCORE_PER_RESEARCH_LAB
        + max(0, int(aquafarms)) * SCORE_PER_AQUAFARM
        + max(0, int(amusement_parks)) * SCORE_PER_AMUSEMENT_PARK
        + max(0, int(power_plants)) * SCORE_PER_POWER_PLANT
        + max(0, int(villages)) * SCORE_PER_VILLAGE
        + max(0, int(towns)) * SCORE_PER_TOWN
        + max(0, int(cities)) * SCORE_PER_CITY
        + liquid // SCORE_FUNDS_DIV
        + max(0, int(food)) // SCORE_FOOD_DIV
    )


def _parse_level(raw: Any) -> int:
    try:
        value = int(raw or 0)
    except (TypeError, ValueError):
        return 0
    return max(0, min(9, value))


@dataclass
class Cell:
    terrain: str = "sea"
    building: Optional[str] = None
    trees: int = 0  # only meaningful on 森；植林起點 TREE_MIN
    # SQL disaster scar. Empty on a normal cell. Color is stored so a
    # reopened save paints the same mark without rerolling.
    mark: str = ""
    mark_color: Tuple[int, int, int] = ()
    mark_shape: str = ""
    # 施設等級（0 = 未升級）。方針每次付錢升一級，效果隨等級放大，
    # 這是後期可以一直買的資金出口。
    level: int = 0
    # Set when the idle SQL sim placed this building. Old map disasters
    # may strike the cell, but they do not remove it.
    policy_spawn: bool = False
    # Axis whose spawn rule placed it ('' for anything placed by hand).
    spawn_axis: str = ""
    struck: str = ""
    # 最近一次踐踏實際扣掉的數字（資金／糧食／設施等級），方格資訊會顯示。
    struck_cost: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "terrain": self.terrain,
            "building": self.building,
        }
        if self.terrain == "forest" or self.trees:
            data["trees"] = int(self.trees)
        if self.mark:
            data["mark"] = self.mark
            data["mark_shape"] = self.mark_shape or "circle"
            if len(self.mark_color) == 3:
                data["mark_color"] = [int(c) for c in self.mark_color]
        if self.policy_spawn:
            data["policy_spawn"] = True
        if self.spawn_axis:
            data["spawn_axis"] = self.spawn_axis
        if self.level:
            data["level"] = int(self.level)
        if self.struck:
            data["struck"] = self.struck
        if self.struck_cost:
            data["struck_cost"] = self.struck_cost
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Cell":
        terrain = data.get("terrain", "sea")
        building = data.get("building")
        # Legacy: village/town/city were terrains → migrate to grass + building.
        if terrain in SETTLEMENT_BUILDINGS:
            if building in (None, "none"):
                building = terrain
            terrain = "grass"
        if terrain not in TERRAIN:
            # Legacy / unknown → sea
            terrain = "sea"
        if building in (None, "none") or building not in BUILDINGS:
            building = None
        try:
            trees = int(data.get("trees") or 0)
        except (TypeError, ValueError):
            trees = 0
        if terrain == "forest":
            # Legacy saves without trees → treat as newly planted stock.
            trees = clamp_trees(trees if trees > 0 else TREE_MIN)
        else:
            trees = 0
        mark = str(data.get("mark") or "")
        shape = str(data.get("mark_shape") or "")
        color: Tuple[int, int, int] = ()
        raw_color = data.get("mark_color")
        if isinstance(raw_color, (list, tuple)) and len(raw_color) == 3:
            try:
                color = (int(raw_color[0]), int(raw_color[1]), int(raw_color[2]))
            except (TypeError, ValueError):
                color = ()
        if not mark:
            shape = ""
            color = ()
        return cls(
            terrain=terrain,
            building=building,
            trees=trees,
            mark=mark,
            mark_color=color,
            mark_shape=shape,
            policy_spawn=bool(data.get("policy_spawn")),
            spawn_axis=str(data.get("spawn_axis") or ""),
            level=_parse_level(data.get("level")),
            struck=str(data.get("struck") or ""),
            struck_cost=str(data.get("struck_cost") or ""),
        )


@dataclass
class GuestbookEntry:
    """One visitor message on the island bulletin board."""

    id: str
    name: str
    text: str
    at: str  # ISO-ish UTC timestamp

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "text": self.text,
            "at": self.at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Optional["GuestbookEntry"]:
        if not isinstance(data, dict):
            return None
        name = str(data.get("name") or "").strip()
        text = str(data.get("text") or "").strip()
        if not name or not text:
            return None
        entry_id = str(data.get("id") or "").strip() or uuid.uuid4().hex[:12]
        at = str(data.get("at") or "").strip() or _utc_now_iso()
        return cls(
            id=entry_id[:32],
            name=name[:MAX_GUEST_NAME],
            text=text[:MAX_GUEST_TEXT],
            at=at[:40],
        )


@dataclass
class Monster:
    """Color-block 怪獸 placeholder on a land cell (user art later).

    ``kind`` names a row in the SQL ``monsters`` table. Everything the player
    can see about her — label, colour, block glyph, HP, how often she walks,
    how many turns she stays, and how hard she hits each meter — is read from
    that table (``monster_cost``), falling back to ``MONSTERS`` only when the
    SQL cannot be read at all.
    """

    kind: str = "inora"
    i: int = 0
    j: int = 0
    hp: int = 1
    # Turns she has already been on the map. A kind with dwell_turns > 0
    # leaves once this reaches that number.
    turns_on_map: int = 0

    def _meta(self) -> Dict[str, Any]:
        return MONSTERS.get(self.kind) or MONSTERS["inora"]

    def label(self) -> str:
        from .monster_cost import kind_label

        return kind_label(self.kind, str(self._meta()["label"]))

    def color(self) -> Tuple[int, int, int]:
        from .monster_cost import kind_color

        found = kind_color(self.kind)
        if found is not None:
            return found
        return tuple(self._meta()["color"])  # type: ignore[return-value]

    def glyph(self) -> str:
        from .monster_cost import kind_glyph

        return kind_glyph(self.kind)

    def blurb(self) -> str:
        from .monster_cost import kind_blurb

        return kind_blurb(self.kind)

    def move_bp(self) -> int:
        from .monster_cost import kind_move_bp

        return kind_move_bp(self.kind)

    def dwell_turns(self) -> int:
        from .monster_cost import kind_dwell_turns

        return kind_dwell_turns(self.kind)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "i": self.i,
            "j": self.j,
            "hp": self.hp,
            "turns": int(self.turns_on_map),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Optional["Monster"]:
        if not isinstance(data, dict):
            return None
        kind = str(data.get("kind") or "inora").strip()
        if kind not in MONSTERS:
            kind = "inora"
        try:
            i = int(data.get("i"))
            j = int(data.get("j"))
            hp = int(data.get("hp") if data.get("hp") is not None else MONSTERS[kind]["hp"])
            turns = int(data.get("turns") or 0)
        except (TypeError, ValueError):
            return None
        if hp <= 0:
            return None
        return cls(kind=kind, i=i, j=j, hp=hp, turns_on_map=max(0, turns))


# One autonomous sim turn per hour. The player does not press a key to advance.
SETTLE_INTERVAL_SEC = 3600
# A bad or very old stamp must not run thousands of turns in one wake-up.
SETTLE_CATCHUP_CAP = 168
# The window looks this often. The sim still moves only when an hour is due.
SETTLE_POLL_MS = 60_000


def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _utc_from_epoch(epoch: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(epoch)))


def _parse_utc_iso(text: str) -> Optional[int]:
    """UTC ISO ``YYYY-MM-DDTHH:MM:SSZ`` → epoch seconds, or None."""
    raw = str(text or "").strip()
    if raw.endswith("Z"):
        raw = raw[:-1]
    if not raw:
        return None
    try:
        return int(calendar.timegm(time.strptime(raw, "%Y-%m-%dT%H:%M:%S")))
    except (OverflowError, ValueError):
        return None


def _parse_comments(raw: Any) -> List[GuestbookEntry]:
    if not isinstance(raw, list):
        return []
    out: List[GuestbookEntry] = []
    for item in raw:
        entry = GuestbookEntry.from_dict(item if isinstance(item, dict) else {})
        if entry is not None:
            out.append(entry)
    return out[-MAX_GUEST_COMMENTS:]


def _parse_monsters(raw: Any, size: int) -> List[Monster]:
    if not isinstance(raw, list):
        return []
    out: List[Monster] = []
    for item in raw:
        m = Monster.from_dict(item if isinstance(item, dict) else {})
        if m is None:
            continue
        if not (0 <= m.i < size and 0 <= m.j < size):
            continue
        out.append(m)
        if len(out) >= MAX_MONSTERS:
            break
    return out


def _stable_seed(island_id: str, created_at: str) -> int:
    """Replay seed from the island identity. Not Python's salted hash()."""
    n = 2166136261
    for ch in f"{island_id}|{created_at}":
        n = ((n ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return n or 1


def _clean_codex(raw: Any) -> List[str]:
    """Seen building ids, first-seen order, unknown keys dropped."""
    out: List[str] = []
    seen = set()
    if not isinstance(raw, list):
        return out
    for item in raw:
        key = str(item or "")
        if not key or key not in BUILDINGS or key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


# 歷史記錄 keeps 方向, disasters, and hourly meter lines (消耗糧食,
# 秘書維護, and the other upkeep notes) after the short log trims them.
# A full catch-up is 168 hours, about a dozen meter lines an hour, so the
# cap holds several weeks before anything is dropped.
HISTORY_CAP = 6000
_HISTORY_MARKS = (
    "方向：",
    "消耗糧食",
    "人口 stub",
    "糧食不足",
    "糧食供給只夠",
    "陸地稅收",
    "都市維護費",
    "自動升級",
    "島上自給",
    "晚期設施",
    "填海造陸",
    "銀行緩衝存款",
    "資金超上限捨棄",
    "秘書維護",
    "秘書與農業研發",
    "秘書政務效率",
    "產糧",
    "產資",
    "觀光收入",
    "火災",
    "颱風",
    "地震！",
    "地震謠言",
    "海嘯",
    "噴火",
    "受創仍在",
    "踐踏",
    "季節轉為",
    "蟲害",
    "強風",
    "小潮汛",
    "騷動",
    "旱魃",
    "疫病",
    "景氣低迷",
    "鹽害",
    "離島潮",
    "濃霧",
    "損失減少",
    # 顧問加成、顧問建議、顧問養成與事件、以及資料驅動成就的達成一覽。
    "顧問",
    "建議：",
    "成就",
    # 島際關係與交戰。攻擊行帶資金／糧食／人口數字，對帳才加得回去。
    "島際",
    "來襲",
    "警報：",
    # 每小時自主指令。行裡寫資金／糧食實際差額，歷史對帳才加得回去。
    "自主：",
    # 天氣與經典島嶼事件。改量表的行必須留在歷史裡，對帳才加得回去。
    "天氣：",
    "降雨潤林",
    "雷電停電",
    "雪阻採掘",
    "日照乾旱",
    "隕石",
    "巨大隕石",
    "地盤沈下",
    "埋藏金",
    "礦脈",
    "飢荒毀損",
    "友好貿易",
    "寶船",
    "海賊掠奪",
    "豐漁",
    "豐作",
    "移住希望",
    "觀光熱潮",
    "硬化",
    "連走兩格",
    "怪獸派遣",
    "雷雪停射",
)


def _keep_in_history(msg: str) -> bool:
    return any(mark in msg for mark in _HISTORY_MARKS)

def _parse_history(data: Dict[str, Any]) -> List[str]:
    raw = data.get("history") if isinstance(data, dict) else None
    if isinstance(raw, list):
        lines = [str(item) for item in raw if str(item).strip()]
    else:
        lines = [
            str(item)
            for item in (data.get("log") or [])
            if _keep_in_history(str(item))
        ]
    return lines[-HISTORY_CAP:]


@dataclass
class IslandState:
    size: int = GRID_SIZE
    turn: int = 1
    funds: int = START_FUNDS
    food: int = START_FOOD
    population: int = START_POP
    bank_deposit: int = 0  # 銀行緩衝（超 FUNDS_SOFT_CAP 溢出；無銀行則捨棄）
    attract_pending: bool = False  # 誘致活動：下一次 next_turn 額外人口
    satellite_active: bool = False  # 觀測衛星在軌：減震／海嘯／噴火
    name: str = "箱庭島"
    player_name: str = "島主"  # 本島玩家／島主顯示名
    created_at: str = ""  # 建島時間（UTC ISO）；空則於 __post_init__ 填入
    policy: str = ""  # legacy single choice; effects ignore it
    # (id, turns left). 0 means 生效中. A row with turns left is 實施中 and
    # still occupies a slot.
    policy_orders: List[Tuple[str, int]] = field(default_factory=list)
    achievements: List[str] = field(default_factory=list)
    secretaries: List[Secretary] = field(default_factory=list)
    active_secretary_id: str = ""
    secretary_slots: int = SECRETARY_SLOT_START
    # 秘書助理：顧問池的一個 id（空 = 沒指派）。加成走 SQL 的顧問效果表。
    advisor_id: str = ""
    # 上一個整點顧問說的那句建議（key = advisor_advice.id）。畫面顯示用。
    advisor_advice_key: str = ""
    advisor_advice_text: str = ""
    # 顧問養成：每位顧問累積的任職回合（advisor id → turns）。換人不歸零。
    advisor_duty: Dict[str, int] = field(default_factory=dict)
    # 已發生的顧問事件 id（統計與畫面顯示用）。
    advisor_event_log: List[int] = field(default_factory=list)
    # 顧問事件帶來的分數（存量，直接加在島分數上）。
    advisor_score: int = 0
    # 近期災害發生的回合，顧問與成就都用它判斷「災害頻繁」。
    disaster_turns: List[int] = field(default_factory=list)
    research: Dict[str, int] = field(default_factory=dict)
    dialogue_dismissed: str = ""
    # Idle direction. Empty until the player picks 主方針／副方針.
    # Only those two rows from hakoniwa/sql/hakoniwa_sim.sql apply each turn.
    direction_primary: str = ""
    direction_secondary: str = ""
    sim_seed: int = 0  # 0 → derived in __post_init__; saved so replays match
    # UTC ISO. The next sim turn is due one hour after this stamp.
    last_settled_at: str = ""
    military: int = 0  # idle 軍備，不進頂部狀態列
    codex: List[str] = field(default_factory=list)  # buildings that have appeared
    cells: List[List[Cell]] = field(default_factory=list)
    log: List[str] = field(default_factory=list)
    # 方向 and disaster lines kept for 歷史記錄 after the short log trims them.
    history: List[str] = field(default_factory=list)
    comments: List[GuestbookEntry] = field(default_factory=list)
    monsters: List[Monster] = field(default_factory=list)
    island_id: str = "home"  # multi-island catalog id (home | demo-* | …)
    # 鄰島快照、關係分數、稱呼、攻擊冷卻。只有本島（id=home）會跑島際結算。
    neighbors: Dict[str, Any] = field(default_factory=dict)
    relations: Dict[str, int] = field(default_factory=dict)
    relation_bands: Dict[str, str] = field(default_factory=dict)
    relation_cooldowns: Dict[str, int] = field(default_factory=dict)
    # 鄰島彼此的關係。鍵是兩個 id 依字母排序後用 | 接起來。
    pair_relations: Dict[str, int] = field(default_factory=dict)
    pair_bands: Dict[str, str] = field(default_factory=dict)
    pair_cooldowns: Dict[str, int] = field(default_factory=dict)
    # 上一小時抽到的天氣 id（clear／cloudy／rain／thunder／snow）。
    weather: str = ""

    def __post_init__(self) -> None:
        if not str(self.created_at or "").strip():
            self.created_at = _utc_now_iso()
        if not str(self.player_name or "").strip():
            self.player_name = "島主"
        self.direction_primary = str(self.direction_primary or "")
        self.direction_secondary = str(self.direction_secondary or "")
        try:
            self.sim_seed = int(self.sim_seed or 0)
        except (TypeError, ValueError):
            self.sim_seed = 0
        if self.sim_seed <= 0:
            self.sim_seed = _stable_seed(self.island_id, self.created_at)
        if not str(self.last_settled_at or "").strip():
            self.last_settled_at = _utc_now_iso()
        else:
            self.last_settled_at = str(self.last_settled_at).strip()
        try:
            self.military = max(0, int(self.military or 0))
        except (TypeError, ValueError):
            self.military = 0
        self._spend_floor = 0
        self._military_floor = 0
        self.codex = _clean_codex(self.codex)
        self.neighbors = dict(self.neighbors or {})
        self.relations = {
            str(k): int(v) for k, v in dict(self.relations or {}).items()
        }
        self.relation_bands = {
            str(k): str(v) for k, v in dict(self.relation_bands or {}).items()
        }
        self.relation_cooldowns = {
            str(k): max(0, int(v))
            for k, v in dict(self.relation_cooldowns or {}).items()
        }
        self.pair_relations = {
            str(k): int(v) for k, v in dict(self.pair_relations or {}).items()
        }
        self.pair_bands = {
            str(k): str(v) for k, v in dict(self.pair_bands or {}).items()
        }
        self.pair_cooldowns = {
            str(k): max(0, int(v))
            for k, v in dict(self.pair_cooldowns or {}).items()
        }
        self.weather = str(self.weather or "")
        # 鄰島自己過回合，但不再往下帶一層島際，避免巢狀結算。
        self._skip_archipelago = str(self.island_id or "home") != "home"
        fresh = not self.cells
        if fresh:
            self.cells = self._new_map()
            self._log("島已生成：中央 7 格陸地（泥／草），沿岸淺灘，其餘為海。")
            self._log(
                "尚未選定發展方向。資訊→島嶼方針：選一條主方針與一條副方針。"
                "選定後每小時自動結算，不用按鍵推進回合。"
            )
        self.scan_codex()
        self._ensure_secretary()

    def _new_map(self) -> List[List[Cell]]:
        grid = [[Cell("sea") for _ in range(self.size)] for _ in range(self.size)]
        land = center_cluster(self.size)
        land_set = set(land)
        # First cell dirt, rest alternate dirt/grass for readable placeholders.
        for idx, (i, j) in enumerate(land):
            grid[i][j] = Cell("dirt" if idx % 2 == 0 else "grass")
        # Coastal 淺灘 ring: land neighbors that are still deep sea.
        for i, j in land:
            for ni, nj in neighbors(i, j, self.size):
                if (ni, nj) not in land_set and grid[ni][nj].terrain == "sea":
                    grid[ni][nj] = Cell("shallow")
        return grid

    def scan_codex(self) -> None:
        """Remember every building currently on the map. Removals stay 已見."""
        for row in self.cells:
            for c in row:
                if c.building:
                    self.remember_building(c.building)

    def remember_building(self, kind: str) -> None:
        if not kind or kind not in BUILDINGS or kind in self.codex:
            return
        self.codex.append(kind)

    def cycle_direction(self, pid: str) -> str:
        """Pick or clear one development policy.

        First free slot is 主方針, then 副方針. Clicking the primary promotes
        the secondary. A pair listed in policy_exclusions is refused.
        Returns ``ok`` or a short Chinese reason.
        """
        from .simdb import exclusion_reason, policy_row

        pid = str(pid or "").strip()
        if policy_row(pid) is None:
            return "沒有這條方針"
        if self.direction_primary == pid:
            self.direction_primary = self.direction_secondary
            self.direction_secondary = ""
            return "ok"
        if self.direction_secondary == pid:
            self.direction_secondary = ""
            return "ok"
        if not self.direction_primary:
            self.direction_primary = pid
            if self.direction_secondary:
                reason = exclusion_reason(pid, self.direction_secondary)
                if reason:
                    self.direction_secondary = ""
            return "ok"
        reason = exclusion_reason(self.direction_primary, pid)
        if reason:
            return reason
        self.direction_secondary = pid
        return "ok"

    def set_direction(self, primary: str, secondary: str) -> str:
        """Set both direction slots at once. Empty primary clears the pair."""
        from .simdb import exclusion_reason, policy_row

        primary = str(primary or "").strip()
        secondary = str(secondary or "").strip()
        if secondary and not primary:
            primary, secondary = secondary, ""
        if primary and policy_row(primary) is None:
            return "沒有這條方針"
        if secondary and policy_row(secondary) is None:
            return "沒有這條方針"
        if primary and secondary and primary == secondary:
            secondary = ""
        if primary and secondary:
            reason = exclusion_reason(primary, secondary)
            if reason:
                return reason
        self.direction_primary = primary
        self.direction_secondary = secondary
        return "ok"

    def seconds_until_settle(self, now: Optional[float] = None) -> int:
        """Seconds until the next hourly sim turn. 0 means at least one is due."""
        now_i = int(time.time() if now is None else now)
        last = _parse_utc_iso(self.last_settled_at)
        if last is None:
            return SETTLE_INTERVAL_SEC
        remain = SETTLE_INTERVAL_SEC - (now_i - last)
        if remain <= 0:
            return 0
        return int(remain)

    def settle_due(self, now: Optional[float] = None) -> List[str]:
        """Run ``next_turn`` once for each elapsed hour since ``last_settled_at``.

        This is the unattended loop. A fresh island (no stamp yet) only stamps
        the clock and waits a full hour. Notes are the combined turn notes.
        """
        now_i = int(time.time() if now is None else now)
        last = _parse_utc_iso(self.last_settled_at)
        if last is None:
            self.last_settled_at = _utc_from_epoch(now_i)
            return []
        if now_i < last:
            return []
        due = (now_i - last) // SETTLE_INTERVAL_SEC
        if due <= 0:
            return []
        due = min(int(due), SETTLE_CATCHUP_CAP)
        notes: List[str] = []
        for _ in range(due):
            notes.extend(self.next_turn())
        self.last_settled_at = _utc_from_epoch(last + due * SETTLE_INTERVAL_SEC)
        return notes

    def _log(self, msg: str) -> None:
        self.log.append(msg)
        if len(self.log) > 80:
            self.log = self.log[-80:]
        if _keep_in_history(msg):
            self.history.append(msg)
            if len(self.history) > HISTORY_CAP:
                self._trim_history()

    def _trim_history(self) -> None:
        """Drop the oldest detail line first; 方向 lines are the ones to keep.

        A full-week catch-up adds about a dozen meter lines an hour. Trimming
        head-first would eventually erase every early 方向 line, so those are
        protected while detail lines are dropped instead.
        """
        excess = len(self.history) - HISTORY_CAP
        kept: List[str] = []
        for line in self.history:
            if excess > 0 and "方向：" not in line:
                excess -= 1
                continue
            kept.append(line)
        if excess > 0:
            # Only 方向 lines left over the cap: drop the oldest of those.
            kept = kept[excess:]
        self.history = kept

    def history_panel_text(self) -> str:
        """歷史記錄框: older 方向／disaster lines, then the latest log lines."""
        recent = list(self.log[-30:])
        recent_set = set(recent)
        kept = [line for line in self.history if line not in recent_set]
        parts = []
        if kept:
            parts.append("\n".join(kept))
        if recent:
            parts.append("\n".join(recent))
        return "\n".join(parts)

    def cell(self, i: int, j: int) -> Cell:
        return self.cells[i][j]

    def is_land(self, i: int, j: int) -> bool:
        return self.cell(i, j).terrain in LAND_TERRAINS

    def land_count(self) -> int:
        return sum(
            1 for row in self.cells for c in row if c.terrain in LAND_TERRAINS
        )

    def building_count(self, kind: str) -> int:
        return sum(1 for row in self.cells for c in row if c.building == kind)

    def _adjacent_to_land(self, i: int, j: int) -> bool:
        return any(self.is_land(ni, nj) for ni, nj in neighbors(i, j, self.size))

    def _adjacent_to_sea(self, i: int, j: int) -> bool:
        """True if any neighbor is 海／淺灘／油田 (coastal land for 港灣／防波堤)."""
        for ni, nj in neighbors(i, j, self.size):
            if self.cell(ni, nj).terrain in WATER_TERRAINS:
                return True
        return False

    def _sea_neighbor_count(self, i: int, j: int) -> int:
        """How many adjacent water cells (海嘯風險 stub)."""
        return sum(
            1
            for ni, nj in neighbors(i, j, self.size)
            if self.cell(ni, nj).terrain in WATER_TERRAINS
        )

    def _has_breakwater_neighbor(self, i: int, j: int) -> bool:
        """Adjacent 防波堤 mitigates tsunami (self breakwater also counts)."""
        if self.cell(i, j).building == "breakwater":
            return True
        return any(
            self.cell(ni, nj).building == "breakwater"
            for ni, nj in neighbors(i, j, self.size)
        )

    def cells_within(self, i: int, j: int, radius: int) -> List[Coord]:
        """Hex BFS: all in-bounds cells within ``radius`` steps (includes self)."""
        if radius < 0:
            return []
        seen = {(i, j)}
        frontier: List[Coord] = [(i, j)]
        for _ in range(radius):
            nxt: List[Coord] = []
            for ci, cj in frontier:
                for ni, nj in neighbors(ci, cj, self.size):
                    if (ni, nj) not in seen:
                        seen.add((ni, nj))
                        nxt.append((ni, nj))
            frontier = nxt
        return list(seen)

    def defense_positions(self) -> List[Coord]:
        return [
            (i, j)
            for i in range(self.size)
            for j in range(self.size)
            if self.cell(i, j).building == "defense"
        ]

    def undersea_base_count(self) -> int:
        return self.building_count("undersea_base")

    def has_missile_base(self) -> bool:
        """True if ≥1 飛彈基地 or 海底基地 (catalog: same launch privilege)."""
        return (
            self.building_count("missile_base") > 0
            or self.undersea_base_count() > 0
        )

    def has_harbor(self) -> bool:
        return self.building_count("harbor") > 0

    def has_shipyard(self) -> bool:
        return self.building_count("shipyard") > 0

    def monument_count(self) -> int:
        return self.building_count("monument")

    def has_bank(self) -> bool:
        return self.building_count("bank") > 0

    def has_supermarket(self) -> bool:
        return self.building_count("supermarket") > 0

    def shrine_count(self) -> int:
        return self.building_count("shrine")

    def park_count(self) -> int:
        return self.building_count("park")

    def airport_count(self) -> int:
        return self.building_count("airport")

    def has_airport(self) -> bool:
        return self.airport_count() > 0

    def rocket_base_count(self) -> int:
        return self.building_count("rocket_base")

    def has_rocket_base(self) -> bool:
        return self.rocket_base_count() > 0

    def hotel_count(self) -> int:
        return self.building_count("hotel")

    def has_hotel(self) -> bool:
        return self.hotel_count() > 0

    def casino_count(self) -> int:
        return self.building_count("casino")

    def has_casino(self) -> bool:
        return self.casino_count() > 0

    def university_count(self) -> int:
        return self.building_count("university")

    def has_university(self) -> bool:
        return self.university_count() > 0

    def research_lab_count(self) -> int:
        return self.building_count("research_lab")

    def has_research_lab(self) -> bool:
        return self.research_lab_count() > 0

    def aquafarm_count(self) -> int:
        return self.building_count("aquafarm")

    def amusement_park_count(self) -> int:
        return self.building_count("amusement_park")

    def power_plant_count(self) -> int:
        return self.building_count("power_plant")

    def has_satellite(self) -> bool:
        return bool(self.satellite_active)

    def rocket_launch_cost(self) -> int:
        """觀測衛星發射費用；有大學則享研究折扣（科技 stub）."""
        cost = COST_ROCKET_LAUNCH
        if self.has_university():
            cost = max(0, cost - UNIVERSITY_TECH_DISCOUNT)
        return cost

    def terrain_count(self, kind: str) -> int:
        return sum(1 for row in self.cells for c in row if c.terrain == kind)

    def can_trade_export(self) -> bool:
        """貿易輸出：島上須有港灣或造船所。"""
        return self.has_harbor() or self.has_shipyard()

    def can_buy_food(self) -> bool:
        """超市買糧：島上須有超市。"""
        return self.has_supermarket()

    def can_bank_transfer(self) -> bool:
        """銀行存提：島上須有銀行。"""
        return self.has_bank()

    def island_score(self) -> int:
        """簡易島分數（順位／國威 stub；紀念碑／神社權重大）."""
        total = compute_island_score(
            population=self.population,
            funds=self.funds,
            food=self.food,
            land=self.land_count(),
            monuments=self.monument_count(),
            farms=self.building_count("farm"),
            factories=self.building_count("factory"),
            quarries=self.building_count("quarry"),
            mountains=(
                self.terrain_count("mountain")
                + self.terrain_count("onsen_mountain")
            ),
            harbors=self.building_count("harbor"),
            shipyards=self.building_count("shipyard"),
            breakwaters=self.building_count("breakwater"),
            oilfields=self.terrain_count("oilfield"),
            defenses=self.building_count("defense"),
            missile_bases=self.building_count("missile_base"),
            undersea_bases=self.undersea_base_count(),
            villages=(
                self.building_count("village")
                + self.building_count("onsen_village")
            ),
            towns=self.building_count("town"),
            cities=self.building_count("city"),
            banks=self.building_count("bank"),
            supermarkets=self.building_count("supermarket"),
            shrines=self.shrine_count(),
            parks=self.park_count(),
            airports=self.airport_count(),
            rocket_bases=self.rocket_base_count(),
            hotels=self.hotel_count(),
            casinos=self.casino_count(),
            universities=self.university_count(),
            research_labs=self.research_lab_count(),
            aquafarms=self.aquafarm_count(),
            amusement_parks=self.amusement_park_count(),
            power_plants=self.power_plant_count(),
            decoys=self.building_count("decoy"),
            satellite_active=self.has_satellite(),
            bank_deposit=self.bank_deposit,
        )
        base = total + self.achievement_score() + self._building_table_score()
        # 顧問事件帶來的分數（存量）先加進來，再套顧問與成就的百分比。
        base += int(getattr(self, "advisor_score", 0) or 0)
        # 顧問與成就的分數加成：與資金／糧食同一條 SQL 百分比路徑，取整。
        from .advisor import bonus_bp, basis_points

        return max(0, base + basis_points(base, bonus_bp(self).get("score", 0)))

    def tourist_appearance(self, i: int, j: int) -> Tuple[str, Optional[str]]:

        """觀光者所見：飛彈基地→森；海底基地→海；紙糊假設施→防衛（定本 §4.2）.

        Catalog §4.2. Owner / developer view keeps the true cell.

        """
        c = self.cell(i, j)
        if c.building == "missile_base":
            return "forest", None

        if c.building == "undersea_base":
            return "sea", None
        if c.building == "decoy":
            return c.terrain, "defense"

        return c.terrain, c.building

    def happiness_bonus(self) -> int:
        """安穩 stub：紀念碑＋神社＋公園＋遊樂園帶來的輕量人口成長加成。"""
        return (
            self.monument_count() * HAPPINESS_POP_PER_MONUMENT
            + self.shrine_count() * HAPPINESS_POP_PER_SHRINE
            + self.park_count() * HAPPINESS_POP_PER_PARK
            + self.amusement_park_count() * HAPPINESS_POP_PER_AMUSEMENT
        )

    def _food_supported_pop(self, food_gain: int) -> int:
        """Maximum population whose per-turn food need fits this hour's supply.

        Need is ``max(MIN_FOOD_NEED, (pop // 500) * 100)``, so a supply of
        ``bands * 100`` feeds up to ``500 * bands + 499`` people. Capping
        growth here stops an island without farms from growing past its food
        and then starving down hour after hour.
        """
        gain = max(0, int(food_gain))
        if gain < MIN_FOOD_NEED:
            return 0
        bands = gain // FOOD_PER_500_POP
        return min(20000, FOOD_PER_500_POP_GROUP * bands + (FOOD_PER_500_POP_GROUP - 1))

    def missile_cost(self) -> int:
        """Cheaper 飛彈 when ≥1 飛彈基地 exists (local-first stub)."""
        return COST_MISSILE_CHEAP if self.has_missile_base() else COST_MISSILE

    def protected_by_defense(self, i: int, j: int) -> bool:
        """True if (i,j) is within DEFENSE_RADIUS of any 防衛設施."""
        for di, dj in self.defense_positions():
            if (i, j) in self.cells_within(di, dj, DEFENSE_RADIUS):
                return True
        return False

    def has_monster(self) -> bool:
        return bool(self.monsters)

    def monster_at(self, i: int, j: int) -> Optional[Monster]:
        for m in self.monsters:
            if m.i == i and m.j == j:
                return m
        return None

    def can_landfill(self, i: int, j: int) -> bool:
        """填海：海→淺灘 or 淺灘→荒地；須鄰陸（有建築的海／淺灘不可）."""
        c = self.cell(i, j)
        if c.building is not None:
            return False
        if c.terrain not in ("sea", "shallow"):
            return False
        return self._adjacent_to_land(i, j)

    def can_level(self, i: int, j: int) -> bool:
        """整地：荒地→平地、清建築（含村／町／都市）、森→平地；山→荒地。"""
        if self.monster_at(i, j) is not None:
            return False
        c = self.cell(i, j)
        if c.terrain not in LAND_TERRAINS:
            return False
        if c.building is not None:
            return True
        if (
            c.terrain in ("dirt", "crater", "forest")
            or c.terrain in MOUNTAIN_FAMILY
        ):
            return True
        return False  # empty 平地 — nothing to do

    def can_raise_mountain(self, i: int, j: int) -> bool:
        """造山／隆起：空的荒地或平地→山。"""
        if self.monster_at(i, j) is not None:
            return False
        c = self.cell(i, j)
        return c.terrain in ("dirt", "grass") and c.building is None

    def can_afforest(self, i: int, j: int) -> bool:
        """植林：空平地→森。"""
        if self.monster_at(i, j) is not None:
            return False
        c = self.cell(i, j)
        return c.terrain == "grass" and c.building is None

    def can_harvest(self, i: int, j: int) -> bool:
        """伐採：森→平地並瞬售木材。"""
        if self.monster_at(i, j) is not None:
            return False
        c = self.cell(i, j)
        return c.terrain == "forest"

    def building_unlock_met(self, kind: str) -> Tuple[bool, str]:
        """Island unlock gate for placeable buildings (建築抽屜硬鎖).

        Returns (met, reason). Terrain placement is checked separately.
        """
        prereq = BUILDING_UNLOCK_PREREQS.get(kind)
        if prereq is None:
            return True, ""
        req, reason = prereq
        if self.building_count(req) > 0:
            return True, ""
        return False, reason

    def policy_key(self) -> str:
        """Legacy single choice. Unknown values read as empty. Effects ignore it."""
        return self.policy if self.policy in _LEGACY_POLICIES else ""

    def policy_slot_count(self) -> int:
        """Slots follow population: 1, then 3 at 町, then 4 at 都市.

        A smaller population later does not drop policies already in force.
        """
        if self.population >= TOWN_TO_CITY_POP:
            return 4
        if self.population >= VILLAGE_TO_TOWN_POP:
            return 3
        return 1

    def policy_slots_used(self) -> int:
        return len(self.policy_orders)

    def policy_turns(self, pid: str) -> Optional[int]:
        for key, turns in self.policy_orders:
            if key == pid:
                return turns
        return None

    def active_policy_ids(self) -> List[str]:
        """生效中 only. 實施中 rows occupy a slot and do not move numbers."""
        return [
            pid
            for pid, turns in self.policy_orders
            if turns <= 0 and pid in POLICY_SPECS
        ]

    def policy_modifier_sum(self, key: str) -> int:
        total = 0
        for pid in self.active_policy_ids():
            total += int(POLICY_SPECS[pid].get(key, 0))
        return total

    def policy_spawn_factor(self) -> float:
        factor = 1.0
        for pid in self.active_policy_ids():
            factor *= float(POLICY_SPECS[pid].get("spawn", 1.0))
        return factor

    def toggle_policy(self, pid: str) -> bool:
        """Adopt or drop one policy.

        Either change costs POLICY_SWAP_COST and does nothing when funds are
        short. Adopting into a full slot list also does nothing. A new row
        starts 實施中 and counts toward the slot immediately.
        """
        if pid not in POLICY_SPECS or self.funds < POLICY_SWAP_COST:
            return False
        kept = [item for item in self.policy_orders if item[0] != pid]
        if len(kept) == len(self.policy_orders):
            if not self.policy_unlocked(pid):
                return False
            if len(self.policy_orders) >= self.policy_slot_count():
                return False
            self.funds -= POLICY_SWAP_COST
            self.policy_orders.append((pid, POLICY_LEAD_TURNS))
            return True
        self.funds -= POLICY_SWAP_COST
        self.policy_orders = kept
        return True

    def advance_policies(self) -> List[str]:
        """Count 實施中 down by one turn. Reaching 0 makes the row 生效中."""
        notes: List[str] = []
        updated: List[Tuple[str, int]] = []
        for pid, turns in self.policy_orders:
            if pid not in POLICY_SPECS:
                continue
            if turns > 0:
                turns -= 1
                if turns == 0:
                    notes.append(f"方針生效：{POLICY_SPECS[pid]['label']}")
            updated.append((pid, turns))
        self.policy_orders = updated
        return notes

    def _ensure_secretary(self) -> None:
        """Old saves and a new island both start with 艾莉絲 on duty."""
        if not self.research:
            self.research = _parse_research(None)
        else:
            self.research = _parse_research(self.research)
        if self.secretary_slots < 1:
            self.secretary_slots = SECRETARY_SLOT_START
        self.secretary_slots = max(
            SECRETARY_SLOT_START,
            min(SECRETARY_SLOT_CAP, int(self.secretary_slots)),
        )
        if not self.secretaries:
            self.secretaries = [
                Secretary(id="alice", template="alice", level=4, duty=0, rarity="SR")
            ]
            self.active_secretary_id = "alice"
        if self.secretary_slots < len(self.secretaries):
            self.secretary_slots = len(self.secretaries)
        ids = {sec.id for sec in self.secretaries}
        if self.active_secretary_id not in ids:
            self.active_secretary_id = self.secretaries[0].id

    def active_secretary(self) -> Optional[Secretary]:
        for sec in self.secretaries:
            if sec.id == self.active_secretary_id:
                return sec
        return self.secretaries[0] if self.secretaries else None

    def secretary_upkeep(self) -> int:
        """Negative funds per turn for the secretary on duty."""
        sec = self.active_secretary()
        if sec is None:
            return 0
        return -int(sec.spec()["upkeep"])

    def secretary_efficiency_bonus(self, positive: int) -> int:
        """政務效率：a percent of this turn's positive funds yield.

        Alice carries it as her LV.4 line. Other cards need the efficiency perk.
        """
        sec = self.active_secretary()
        if sec is None or positive <= 0:
            return 0
        if sec.template != "alice" and "efficiency" not in sec.perks():
            return 0
        percent = int(sec.spec().get("efficiency") or 0)
        if percent <= 0:
            return 0
        return int(positive) * percent // 100

    def secretary_food_bonus(self, produced: int) -> int:
        """農務指導：+10% of food produced, or +2 when nothing was produced."""
        sec = self.active_secretary()
        if sec is None or "farming" not in sec.perks():
            return 0
        percent = int(produced) * SECRETARY_FOOD_PERCENT // 100
        if percent >= SECRETARY_FOOD_FLOOR:
            return percent
        return SECRETARY_FOOD_FLOOR

    def secretary_spawn_factor(self) -> float:
        """防災雷達 multiplies the real monster chance. 1.0 when she has no radar."""
        sec = self.active_secretary()
        if sec is None or "radar" not in sec.perks():
            return 1.0
        return float(sec.spec().get("spawn") or 1.0)

    def greenhouse_food(self) -> int:
        if self.research_done(RESEARCH_GREENHOUSE):
            return GREENHOUSE_FOOD
        return 0

    def research_done(self, key: str) -> bool:
        return int(self.research.get(key, -1)) == 0

    def policy_unlocked(self, pid: str) -> bool:
        """防空戰備戒嚴 waits on the drone net. 誘捕 waits on the ecology lab."""
        if pid == "martial":
            return self.research_done(RESEARCH_DRONE)
        if pid == "lure":
            return self.research_done(RESEARCH_LURE)
        return pid in POLICY_SPECS

    def roster_full(self) -> bool:
        return len(self.secretaries) >= self.secretary_slots

    def _add_secretary(self, template: str, rarity: str) -> str:
        sec = Secretary(
            id=uuid.uuid4().hex[:8],
            template=template,
            level=1,
            duty=0,
            rarity=rarity,
        )
        self.secretaries.append(sec)
        return secretary_result_line(template, rarity)

    def _roll_headhunt_card(self) -> Tuple[str, str]:
        roll = random.random()
        if roll < 0.10:
            return "hilda", "SSR"
        if roll < 0.30:
            return "chris", "SR"
        return "mark", "SR"

    def recruit(self, kind: str) -> str:
        """Spend funds and roll. A full dorm spends nothing."""
        if kind == "ten":
            need = 10
            cost = SECRETARY_TEN_COST
        elif kind == "headhunt":
            need = 1
            cost = SECRETARY_HEADHUNT_COST
        else:
            kind = "interview"
            need = 1
            cost = SECRETARY_INTERVIEW_COST
        if len(self.secretaries) + need > self.secretary_slots:
            return ROSTER_FULL_TEXT
        if self.funds < cost:
            return "資金不足。"
        self.funds -= cost
        lines: List[str] = []
        pulls = 10 if kind == "ten" else 1
        for _ in range(pulls):
            if kind == "interview":
                rarity = "C" if random.random() < 0.7 else "R"
                lines.append(self._add_secretary("xiao", rarity))
            else:
                template, rarity = self._roll_headhunt_card()
                lines.append(self._add_secretary(template, rarity))
        return "\n".join(lines)

    def appoint(self, sid: str) -> str:
        """Switch the secretary on duty. Costs 50. Perks apply immediately."""
        target = next((sec for sec in self.secretaries if sec.id == sid), None)
        if target is None:
            return ""
        if target.id == self.active_secretary_id:
            return f"已任命 [{target.name()}] 為現任總助理，加成即時生效。"
        if self.funds < SECRETARY_SWITCH_COST:
            return "資金不足。"
        self.funds -= SECRETARY_SWITCH_COST
        self.active_secretary_id = target.id
        return f"已任命 [{target.name()}] 為現任總助理，加成即時生效。"

    def expand_secretary_slots(self) -> str:
        if self.secretary_slots >= SECRETARY_SLOT_CAP:
            return "宿舍已經不能再擴。"
        if self.funds < SECRETARY_EXPAND_COST:
            return "資金不足。"
        self.funds -= SECRETARY_EXPAND_COST
        self.secretary_slots += 1
        return f"宿舍擴充完成，現有 {self.secretary_slots} 欄。"

    # ------------------------------------------------------------- 秘書助理（顧問）
    def advisor(self):
        """The appointed advisor row from SQL, or None."""
        from .advisor import advisor_row

        return advisor_row(self.advisor_id)

    def appoint_advisor(self, advisor_id: str) -> str:
        """指派／更換顧問。加成從下一個整點結算起生效。"""
        from .advisor import advisor_row, cost_to_appoint

        row = advisor_row(str(advisor_id or ""))
        if row is None:
            # Empty id is allowed: it dismisses the advisor.
            if not str(advisor_id or ""):
                self.advisor_id = ""
                self.advisor_advice_key = ""
                self.advisor_advice_text = ""
                return "已解除顧問，島上暫無助理。"
            return "沒有這位顧問。"
        if str(row["id"]) == self.advisor_id:
            return f"{str(row['name'])} 已在崗位上。"
        cost = max(0, cost_to_appoint())
        if cost and self.funds < cost:
            return f"資金不足（交接費 {cost}）。"
        if cost:
            self.funds -= cost
        self.advisor_id = str(row["id"])
        self.advisor_advice_key = ""
        self.advisor_advice_text = ""
        return f"{str(row['name'])} 就任{str(row['title'])}：{str(row['quip'])}"

    def has_chris_level(self, level: int) -> bool:
        return any(
            sec.template == "chris" and sec.level >= level for sec in self.secretaries
        )

    def start_research(self, key: str) -> str:
        if key not in RESEARCH_TURNS:
            return ""
        state = int(self.research.get(key, -1))
        if state == 0:
            return "已解鎖"
        if state > 0:
            return f"研發中　剩餘 {state} 回合"
        if key == RESEARCH_LURE and not self.has_chris_level(3):
            return "未開放"
        cost = 0
        food_cost = 0
        if key == RESEARCH_DRONE:
            cost = 1000
        elif key == RESEARCH_GREENHOUSE:
            cost = 800
            food_cost = 300
        if self.funds < cost or self.food < food_cost:
            return "資金或糧食不足。"
        self.funds -= cost
        self.food -= food_cost
        turns = RESEARCH_TURNS[key]
        if turns <= 0:
            self.research[key] = 0
            return "已解鎖"
        self.research[key] = turns
        return f"研發中　剩餘 {turns} 回合"

    def research_status(self, key: str) -> str:
        state = int(self.research.get(key, -1))
        if state == 0:
            return "已解鎖"
        if state > 0:
            return f"研發中　剩餘 {state} 回合"
        if key == RESEARCH_LURE and not self.has_chris_level(3):
            return "未開放"
        return "可研發"

    def advance_research(self) -> List[str]:
        notes: List[str] = []
        labels = {
            RESEARCH_DRONE: "智慧型無人機防禦網",
            RESEARCH_GREENHOUSE: "氣候溫室農業發展",
            RESEARCH_LURE: "怪獸引誘與生態研究",
        }
        for key in (RESEARCH_DRONE, RESEARCH_GREENHOUSE, RESEARCH_LURE):
            left = int(self.research.get(key, -1))
            if left <= 0:
                continue
            left -= 1
            self.research[key] = left
            if left == 0:
                notes.append(f"研發完成：{labels[key]}")
        return notes

    def advance_secretary(self) -> List[str]:
        sec = self.active_secretary()
        if sec is None or sec.level >= SECRETARY_LEVEL_CAP:
            return []
        sec.duty += 1
        if sec.duty < SECRETARY_LEVEL_TURNS:
            return []
        sec.duty = 0
        sec.level += 1
        return [f"秘書 {sec.name()} 升到 LV.{sec.level}"]

    def dialogue_state(self) -> Dict[str, Any]:
        """One line from food, a monster threat, low funds, or a quiet turn."""
        if self.food < 100:
            key = "food"
            text = (
                f"島主！糧食庫存僅剩 {self.food}，現有人口可能面臨饑荒！"
                "建議立即實施『緊急糧食配給制』。"
            )
            policy = "ration"
            mood = "緊張"
        elif (
            self.monsters
            or self._monster_spawn_chance() >= 0.2
            or self.shown_disaster() >= 3
        ):
            key = "threat"
            text = (
                "報告島主！預測下回合周圍海域將有怪獸出現／暴風雨！"
                "建議啟用『防空戰備戒嚴』或開啟雷達防護！"
            )
            policy = "martial"
            mood = "警告"
        elif self.funds < 300:
            key = "funds"
            text = (
                "島主……國庫資金快要見底了！"
                "是否考慮頒佈『自由貿易免稅港』或暫停部分昂貴的軍備項目？"
            )
            policy = "freeport"
            mood = "緊張"
        else:
            key = "idle"
            text = "島上這回合治安良好，人口持續增長中！請繼續保持這份卓越的執政方針～"
            policy = ""
            mood = "開心"
        return {
            "key": key,
            "text": text,
            "policy": policy,
            "mood": mood,
            "dismissed": self.dialogue_dismissed == key,
        }

    def dismiss_dialogue(self) -> None:
        self.dialogue_dismissed = str(self.dialogue_state()["key"])

    def apply_dialogue_policy(self) -> bool:
        """Adopt the suggested 島嶼方針 when it is unlocked and a slot is free."""
        info = self.dialogue_state()
        pid = str(info.get("policy") or "")
        if not pid or info.get("dismissed"):
            return False
        if not self.policy_unlocked(pid):
            return False
        if self.policy_turns(pid) is not None:
            return True
        return self.toggle_policy(pid)

    def advisory_bonus(self) -> Dict[str, int]:
        """顧問與成就的每回合加成（資金／糧食，整數）。"""
        from .advisor import bonus_deltas

        return bonus_deltas(self)

    def shown_income(self) -> int:
        """Policy, secretary upkeep, achievement, advisor, and idle-direction funds."""
        from .autonomy import direction_deltas

        return (
            self.policy_modifier_sum("funds")
            + self.secretary_upkeep()
            + ACHIEVEMENT_INCOME_EACH * len(self.achievements)
            + int(self.advisory_bonus().get("funds", 0))
            + int(direction_deltas(self).get("funds", 0))
        )

    def shown_turn_balances(self) -> Tuple[int, int, int]:
        """Signed 資金 / 糧食 / 人口 for the next turn.

        Funds add the real building yields to the policy, secretary, and
        achievement modifiers. Food is production minus the turn's need when
        the stock can cover it. Population is only the certain change; the
        0–20 growth roll is not a fixed rate.
        """
        farms = self.building_count("farm")
        factories = self.building_count("factory")
        quarries = self.building_count("quarry")
        (
            farm_labor,
            factory_labor,
            quarry_labor,
            _farm_slots,
            factory_slots,
            quarry_slots,
        ) = assign_labor(self.population, farms, factories, quarries)
        food_gain = scaled_yield(farms * FOOD_PER_FARM, farm_labor, _farm_slots)
        factory_funds = scaled_yield(
            factories * FUNDS_PER_FACTORY, factory_labor, factory_slots
        )
        quarry_funds = scaled_yield(
            quarries * FUNDS_PER_QUARRY, quarry_labor, quarry_slots
        )
        power_plants = self.power_plant_count()
        power_funds = power_plants * FUNDS_PER_POWER_PLANT
        if power_plants > 0 and factory_funds > 0:
            factory_funds += int(factory_funds * POWER_FACTORY_BONUS)
        funds = (
            factory_funds
            + quarry_funds
            + power_funds
            + self.terrain_count("oilfield") * FUNDS_PER_OILFIELD
            + tourism_funds(
                self.airport_count(),
                self.population,
                hotels=self.hotel_count(),
                casinos=self.casino_count(),
                amusement_parks=self.amusement_park_count(),
            )
            + self.shown_income()
            + self.secretary_efficiency_bonus(
                factory_funds
                + quarry_funds
                + power_funds
                + self.terrain_count("oilfield") * FUNDS_PER_OILFIELD
                + tourism_funds(
                    self.airport_count(),
                    self.population,
                    hotels=self.hotel_count(),
                    casinos=self.casino_count(),
                    amusement_parks=self.amusement_park_count(),
                )
            )
        )
        food_gain += self.aquafarm_count() * FOOD_PER_AQUAFARM
        food_need = max(0, (self.population // 500) * FOOD_PER_500_POP)
        if food_need == 0 and self.population > 0:
            food_need = MIN_FOOD_NEED
        if self.food + food_gain >= food_need:
            food = food_gain - food_need
            happy = self.happiness_bonus()
            attract = 0
            if self.attract_pending:
                attract = (
                    ATTRACT_POP_BONUS
                    + ATTRACT_AIRPORT_EXTRA * self.airport_count()
                )
            people = 0
            if farms > 0 or self.land_count() >= 7 or happy > 0 or attract > 0:
                people = farms * 5 + happy + attract
            people = min(max(0, 20000 - self.population), people)
        else:
            food = -self.food
            people = -min(self.population, max(10, self.population // 10))
        food += self.policy_modifier_sum("food")
        food += self.secretary_food_bonus(food_gain)
        food += self.greenhouse_food()
        food += int(self.advisory_bonus().get("food", 0))
        people += self.policy_modifier_sum("people")
        from .autonomy import direction_deltas

        idle = direction_deltas(self)
        food += int(idle.get("food", 0))
        people += int(idle.get("people", 0))
        if people > 0:
            people = min(max(0, 20000 - self.population), people)
        elif people < 0:
            people = max(-self.population, people)
        return funds, food, people

    def shown_air(self) -> int:
        return self.policy_modifier_sum("air")

    def shown_water(self) -> int:
        return self.policy_modifier_sum("water")

    def shown_disaster(self) -> int:
        return self.policy_modifier_sum("disaster")

    def shown_defense(self) -> int:
        """Active 防衛評級 modifiers. Not a separate combat stat."""
        return self.policy_modifier_sum("defense")

    def shown_unemployment(self) -> int:
        return self.policy_modifier_sum("unemployment")

    def shown_crime(self) -> int:
        return self.policy_modifier_sum("crime")

    def shown_green(self) -> int:
        return self.policy_modifier_sum("green")

    def shown_housing(self) -> int:
        """住宅需求 stays 0. No policy moves it."""
        return 0

    def secretary_line(self) -> str:
        # 用戶日後提供 2D 動態角色圖。對白依糧食、怪獸、資金或平靜回合。
        return str(self.dialogue_state()["text"])

    def achievement_score(self) -> int:
        """One-time 島分數 from every earned achievement (model + SQL rows)."""
        total = 0
        for key in self.achievements:
            item = _ACHIEVEMENT_BY_ID.get(key)
            if item is not None:
                total += int(item[2])
        for row in _sql_achievement_rows():
            if str(row["id"]) in self.achievements:
                total += int(row["points"])
        return total

    def achievement_unlocks(self, kind: str) -> bool:
        """An earned achievement can make a building hand-buildable.

        溫泉開村 still lifts the old hard lock on 溫泉村; the data-driven rows in
        ``achievement_unlocks`` do the same for the 晚期建築 they name.
        """
        if kind == "onsen_village" and "onsen_village" in self.achievements:
            return True
        from .achievements import is_unlocked_building

        return is_unlocked_building(self, kind)

    def placement_hard_locked(self, kind: str) -> bool:
        if kind in SPAWN_ONLY_BUILDINGS and not self.achievement_unlocks(kind):
            return True
        return kind in HARD_LOCKED_BUILDINGS and not self.achievement_unlocks(kind)

    def collect_achievements(self) -> List[str]:
        """Grant one-time achievements the current island already satisfies."""
        notes: List[str] = []
        have = set(self.achievements)
        ready: List[str] = []
        if self.building_count("village") > 0:
            ready.append("first_village")
        if self.population >= VILLAGE_TO_TOWN_POP:
            ready.append("pop_town")
        if self.building_count("onsen_village") > 0:
            ready.append("onsen_village")
        if self.turn >= 10:
            ready.append("tenth_turn")
        for key in ready:
            if key in have:
                continue
            _key, label, points = _ACHIEVEMENT_BY_ID[key]
            self.achievements.append(key)
            have.add(key)
            notes.append(f"成就「{label}」分數 +{points}")
        # 資料驅動的成就：條件、分數、加成與解鎖建築都在 advisor_content.sql。
        from .achievements import newly_earned, row_of, unlock_buildings, weighted_buildings, label_of

        for key in newly_earned(self):
            row = row_of(key)
            if row is None:
                continue
            self.achievements.append(key)
            have.add(key)
            points = int(row["points"])
            suffix = f"分數 +{points}" if points else "無一次性分數"
            notes.append(f"成就「{str(row['label'])}」{suffix}")
            placeable = [label_of(kind) for kind in unlock_buildings(key)]
            if placeable:
                notes.append(f"成就解鎖：{'、'.join(placeable)} 可自行建設")
            weighted = [label_of(kind) for kind in weighted_buildings(key)]
            if weighted:
                notes.append(f"成就加成：{'、'.join(weighted)} 更容易自然出現")
        return notes

    def note_disaster(self, turn: int) -> None:
        """Remember a disaster strike so 顧問／成就 can see how often they come."""
        self.disaster_turns.append(int(turn))
        if len(self.disaster_turns) > 200:
            self.disaster_turns = self.disaster_turns[-200:]

    def note_advisor_event(self, event_id: int) -> None:
        """Remember which advisor events have already happened."""
        event_id = int(event_id or 0)
        if event_id <= 0:
            return
        self.advisor_event_log.append(event_id)
        if len(self.advisor_event_log) > 200:
            self.advisor_event_log = self.advisor_event_log[-200:]

    def can_place_building(self, i: int, j: int, kind: str, for_spawn: bool = False) -> bool:
        """Whether ``kind`` can be placed at (i,j) ignoring funds.

        ``for_spawn`` lets the idle sim place 後期建築 (SPAWN_ONLY_BUILDINGS)
        that the build drawer must never offer.
        """
        spawn_only = for_spawn and kind in SPAWN_ONLY_BUILDINGS
        if self.placement_hard_locked(kind) and not spawn_only:
            return False
        if (
            kind not in PLACEABLE_BUILDINGS
            and not spawn_only
            and not self.achievement_unlocks(kind)
        ):
            return False
        ok, _ = self.building_unlock_met(kind)
        if not ok:
            return False
        if self.monster_at(i, j) is not None:
            return False
        c = self.cell(i, j)
        if c.building is not None:
            return False
        if kind in MOUNTAIN_ONLY_BUILDINGS:
            return c.terrain in MOUNTAIN_FAMILY
        if kind in SHALLOW_ONLY_BUILDINGS:
            return c.terrain == "shallow"
        if kind in SEA_ONLY_BUILDINGS:
            return c.terrain == "sea"
        if c.terrain not in BUILDABLE:
            return False
        if kind in COASTAL_BUILDINGS and not self._adjacent_to_sea(i, j):
            return False
        return True

    def place_building(self, i: int, j: int, kind: str) -> str:
        if self.placement_hard_locked(kind):
            label = BUILDINGS[kind]["label"]
            return f"{label}不可直接建設（溫泉山旁的平地才會自然出現）"
        if kind not in PLACEABLE_BUILDINGS and not self.achievement_unlocks(kind):
            return "未知建築"
        ok, reason = self.building_unlock_met(kind)
        if not ok:
            return reason
        if self.monster_at(i, j) is not None:
            return "此格有怪獸，無法建設"
        c = self.cell(i, j)
        # Catalog: 防衛再建設＝自爆清怪（周圍 DEFENSE_RADIUS）.
        if kind == "defense" and c.building == "defense":
            return self.detonate_defense(i, j)
        if c.building is not None:
            return "此格已有建築（請先移除或整地）"
        if kind in MOUNTAIN_ONLY_BUILDINGS:
            if c.terrain not in MOUNTAIN_FAMILY:
                return "採掘場只能建在山上（請先造山或等噴火）"
        elif kind in SHALLOW_ONLY_BUILDINGS:
            if c.terrain != "shallow":
                return "養殖場只能建在淺灘（請先填海造出淺灘）"
        elif kind in SEA_ONLY_BUILDINGS:
            if c.terrain != "sea":
                return "海底基地只能建在深海（不可建在淺灘／油田）"
        elif c.terrain not in BUILDABLE:
            return "只能在平地上建設（請先整地）"
        if kind in COASTAL_BUILDINGS and not self._adjacent_to_sea(i, j):
            label = BUILDINGS[kind]["label"]
            return f"{label}須建在臨海的平地（鄰接海／淺灘／油田）"
        cost = int(BUILDINGS[kind]["cost"])
        if cost <= 0 and kind in SPAWN_ONLY_BUILDINGS:
            # 成就解鎖的晚期建築可以自己蓋，但要付 SQL 的工程費。
            from .simdb import building_build_cost

            cost = max(0, building_build_cost(kind, self.land_count()))
        if self.funds < cost:
            return f"資金不足（需要 {cost}）"
        self.funds -= cost
        c.building = kind
        self.remember_building(kind)
        label = BUILDINGS[kind]["label"]
        self._log(f"回合 {self.turn}：在 ({i},{j}) 建設{label}（−{cost} 資金）")
        return "ok"

    def detonate_defense(self, i: int, j: int) -> str:
        """防衛設施再建設＝自爆：清周圍怪獸；設施自身銷毀（定本）."""
        c = self.cell(i, j)
        if c.building != "defense":
            return "此格沒有防衛設施可自爆"
        if self.funds < COST_DEFENSE:
            return f"資金不足（防衛自爆需要 {COST_DEFENSE}）"
        self.funds -= COST_DEFENSE
        c.building = None
        cleared: List[str] = []
        for ni, nj in self.cells_within(i, j, DEFENSE_RADIUS):
            m = self.monster_at(ni, nj)
            if m is None:
                continue
            self.monsters = [x for x in self.monsters if x is not m]
            cleared.append(f"{m.label()}({ni},{nj})")
        detail = f"；清除怪獸：{'、'.join(cleared)}" if cleared else "；周圍無怪獸"
        self._log(
            f"回合 {self.turn}：防衛設施自爆 ({i},{j})"
            f"（−{COST_DEFENSE} 資金）{detail}"
        )
        return "ok"

    def can_excavate(self, i: int, j: int) -> bool:
        """掘削：空陸→淺灘；淺灘→海；海→探油（可能變海底油田）."""
        if self.monster_at(i, j) is not None:
            return False
        c = self.cell(i, j)
        if c.building is not None:
            return False
        if c.terrain == "sea":
            return True
        if c.terrain == "shallow":
            return True
        if c.terrain in LAND_TERRAINS and c.terrain != "oilfield":
            return True
        return False

    def excavate(self, i: int, j: int) -> str:
        """掘削／探油 stub（定本海上掘削找油田；本機短局發現率提高）."""
        if not self.can_excavate(i, j):
            if self.monster_at(i, j) is not None:
                return "此格有怪獸，無法掘削"
            return "此格無法掘削（須為空陸地、淺灘或海）"
        if self.funds < COST_EXCAVATE:
            return f"資金不足（掘削需要 {COST_EXCAVATE}）"
        c = self.cell(i, j)
        prev = c.terrain
        self.funds -= COST_EXCAVATE
        if prev == "sea":
            if random.random() < OIL_DISCOVER_CHANCE:
                self.cells[i][j] = Cell("oilfield")
                self._log(
                    f"回合 {self.turn}：掘削探油 ({i},{j}) 發現海底油田！"
                    f"（−{COST_EXCAVATE} 資金）"
                )
            else:
                self._log(
                    f"回合 {self.turn}：掘削探油 ({i},{j}) 未發現油田"
                    f"（−{COST_EXCAVATE} 資金）"
                )
            return "ok"
        if prev == "shallow":
            self.cells[i][j] = Cell("sea")
            step = "淺灘→海"
        else:
            # Land (incl. mountain／森／村…) → shallow.
            self.cells[i][j] = Cell("shallow")
            step = f"{TERRAIN[prev]['label']}→淺灘"
        self._log(
            f"回合 {self.turn}：掘削 ({i},{j}) {step}（−{COST_EXCAVATE} 資金）"
        )
        return "ok"

    def export_food(self, lots: int = 1) -> str:
        """貿易輸出：糧食→資金（需港灣或造船所；不推進回合）."""
        if not self.can_trade_export():
            return "需要港灣或造船所才能貿易輸出"
        try:
            lots = int(lots)
        except (TypeError, ValueError):
            lots = 1
        if lots < 1:
            return "輸出批數須至少 1"
        need = lots * FOOD_EXPORT_LOT
        if self.food < need:
            return f"糧食不足（輸出 {lots} 批需 {need} 噸）"
        gain = food_export_funds(lots)
        self.food -= need
        self.funds += gain
        via = []
        if self.has_harbor():
            via.append("港灣")
        if self.has_shipyard():
            via.append("造船所")
        route = "／".join(via) if via else "貿易"
        self._log(
            f"回合 {self.turn}：貿易輸出 {need} 噸糧食→+{gain} 資金"
            f"（經{route}，{lots} 批）"
        )
        return "ok"

    def buy_food(self, lots: int = 1) -> str:
        """超市買糧：資金→糧食（需超市；不推進回合）."""
        if not self.can_buy_food():
            return "需要超市才能買糧"
        try:
            lots = int(lots)
        except (TypeError, ValueError):
            lots = 1
        if lots < 1:
            return "購買批數須至少 1"
        cost = food_buy_cost(lots)
        if self.funds < cost:
            return f"資金不足（買 {lots} 批需 {cost} 資金）"
        gain = lots * FOOD_BUY_LOT
        self.funds -= cost
        self.food += gain
        self._log(
            f"回合 {self.turn}：超市買糧 {gain} 噸（−{cost} 資金，{lots} 批）"
        )
        return "ok"

    def deposit_funds(self, amount: Optional[int] = None) -> str:
        """銀行存款：流動資金→銀行緩衝（需銀行；預設一批 BANK_TRANSFER_LOT）."""
        if not self.can_bank_transfer():
            return "需要銀行才能存款"
        if amount is None:
            amount = BANK_TRANSFER_LOT
        try:
            amount = int(amount)
        except (TypeError, ValueError):
            amount = BANK_TRANSFER_LOT
        if amount < 1:
            return "存款額須至少 1"
        if self.funds < amount:
            return f"流動資金不足（存款需 {amount}）"
        self.funds -= amount
        self.bank_deposit += amount
        self._log(
            f"回合 {self.turn}：銀行存款 +{amount}（流動 {self.funds}／存 {self.bank_deposit}）"
        )
        return "ok"

    def withdraw_funds(self, amount: Optional[int] = None) -> str:
        """銀行提款：銀行緩衝→流動資金（需銀行；預設一批 BANK_TRANSFER_LOT）."""
        if not self.can_bank_transfer():
            return "需要銀行才能提款"
        if amount is None:
            amount = BANK_TRANSFER_LOT
        try:
            amount = int(amount)
        except (TypeError, ValueError):
            amount = BANK_TRANSFER_LOT
        if amount < 1:
            return "提款額須至少 1"
        if self.bank_deposit < amount:
            return f"銀行存款不足（提款需 {amount}，現存 {self.bank_deposit}）"
        self.bank_deposit -= amount
        self.funds += amount
        self._log(
            f"回合 {self.turn}：銀行提款 +{amount}（流動 {self.funds}／存 {self.bank_deposit}）"
        )
        return "ok"

    def attract_population(self) -> str:
        """誘致活動：定本 1000；標記下一次 next_turn 人口更易增（不推進回合）."""
        if self.attract_pending:
            return "本島已安排誘致活動（請先推進回合）"
        if self.funds < COST_ATTRACT:
            return f"資金不足（誘致活動需要 {COST_ATTRACT}）"
        self.funds -= COST_ATTRACT
        self.attract_pending = True
        self._log(
            f"回合 {self.turn}：誘致活動（−{COST_ATTRACT} 資金）"
            f" — 下回合餵飽時人口更易增加"
        )
        return "ok"

    def launch_rocket(self) -> str:
        """觀測衛星發射：需ロケット基地；−rocket_launch_cost()；不推進回合.

        成功後永久標記 satellite_active（減震／海嘯／噴火）。已在軌不可重射。
        有大學時費用較低（研究 buff／下一科技折扣 stub）。
        """
        if not self.has_rocket_base():
            return "需要ロケット基地"
        if self.satellite_active:
            return "觀測衛星已在軌（無需再發射）"
        cost = self.rocket_launch_cost()
        if self.funds < cost:
            return f"資金不足（發射需要 {cost}）"
        self.funds -= cost
        self.satellite_active = True
        discount_note = ""
        if self.has_university() and cost < COST_ROCKET_LAUNCH:
            discount_note = f"；大學研究折扣 −{COST_ROCKET_LAUNCH - cost}"
        self._log(
            f"回合 {self.turn}：ロケット發射觀測衛星"
            f"（−{cost} 資金{discount_note}）— 地震／海嘯／噴火機率下降"
        )
        return "ok"

    def _satellite_disaster_factor(self) -> float:
        """觀測衛星在軌時回傳減災係數，否則 1.0."""
        return SATELLITE_DISASTER_FACTOR if self.satellite_active else 1.0

    def _disaster_mitigation_factor(self) -> float:
        """地震／海嘯／噴火綜合減災：衛星與研究所可疊乘."""
        factor = self._satellite_disaster_factor()
        if self.has_research_lab():
            factor *= RESEARCH_LAB_DISASTER_FACTOR
        return factor

    def _apply_funds_cap(self) -> List[str]:
        """流動資金軟上限：有銀行→溢出進存款；無銀行→捨棄（定本超額捨棄 stub）."""
        notes: List[str] = []
        if self.funds <= FUNDS_SOFT_CAP:
            return notes
        excess = self.funds - FUNDS_SOFT_CAP
        self.funds = FUNDS_SOFT_CAP
        if self.has_bank():
            self.bank_deposit += excess
            notes.append(f"銀行緩衝存款 +{excess}（流動上限 {FUNDS_SOFT_CAP}）")
        else:
            notes.append(f"資金超上限捨棄 −{excess}（無銀行；上限 {FUNDS_SOFT_CAP}）")
        return notes

    def remove_building(self, i: int, j: int) -> str:
        c = self.cell(i, j)
        if c.building is None:
            return "此格沒有建築"
        label = BUILDINGS[c.building]["label"]
        c.building = None
        self._log(f"回合 {self.turn}：移除 ({i},{j}) 的{label}")
        return "ok"

    def landfill(self, i: int, j: int) -> str:
        """填海造陸 placeholder：海→淺灘；淺灘→荒地。"""
        if not self.can_landfill(i, j):
            return "只能填與陸地相鄰的海／淺灘"
        if self.funds < COST_LANDFILL:
            return f"資金不足（填海需要 {COST_LANDFILL}）"
        c = self.cell(i, j)
        self.funds -= COST_LANDFILL
        if c.terrain == "sea":
            self.cells[i][j] = Cell("shallow")
            step = "海→淺灘"
        else:
            self.cells[i][j] = Cell("dirt")
            step = "淺灘→荒地"
        self._log(
            f"回合 {self.turn}：填海 ({i},{j}) {step}（−{COST_LANDFILL} 資金）"
        )
        return "ok"

    def level_land(self, i: int, j: int) -> str:
        """整地：荒地／森→平地；山→荒地；並清除建築（含村／町／都市）。"""
        if not self.can_level(i, j):
            if self.monster_at(i, j) is not None:
                return "此格有怪獸，無法整地（請先發射飛彈）"
            return "此格無需整地（須為荒地、彈坑、山、森、或有建築的陸地）"
        if self.funds < COST_LEVEL:
            return f"資金不足（整地需要 {COST_LEVEL}）"
        c = self.cell(i, j)
        self.funds -= COST_LEVEL
        cleared = c.building
        c.building = None
        prev = c.terrain
        prev_trees = c.trees
        if prev in MOUNTAIN_FAMILY:
            # Catalog 掘削-lite：山／溫泉山→荒地（再整地→平地）.
            c.terrain = "dirt"
            c.trees = 0
        elif prev in ("dirt", "crater", "forest"):
            c.terrain = "grass"
            c.trees = 0
        # grass + building (incl. settlements): terrain stays grass after clear
        parts = [f"({i},{j})"]
        if prev != c.terrain:
            if prev == "forest" and prev_trees:
                parts.append(f"森（{prev_trees}本）→平地")
            elif prev in MOUNTAIN_FAMILY:
                parts.append(f"{TERRAIN[prev]['label']}→荒地")
            else:
                parts.append(f"{TERRAIN[prev]['label']}→平地")
        if cleared:
            parts.append(f"清除{BUILDINGS[cleared]['label']}")
        self._log(
            f"回合 {self.turn}：整地 {' '.join(parts)}（−{COST_LEVEL} 資金）"
        )
        return "ok"

    def raise_mountain(self, i: int, j: int) -> str:
        """造山／隆起 stub：空的荒地或平地→山（定本多靠噴火；本機可主動整備）."""
        if not self.can_raise_mountain(i, j):
            if self.monster_at(i, j) is not None:
                return "此格有怪獸，無法造山"
            return "只能在空的荒地或平地上造山"
        if self.funds < COST_RAISE:
            return f"資金不足（造山需要 {COST_RAISE}）"
        c = self.cell(i, j)
        prev = c.terrain
        self.funds -= COST_RAISE
        self.cells[i][j] = Cell("mountain")
        self._log(
            f"回合 {self.turn}：造山 ({i},{j}) "
            f"{TERRAIN[prev]['label']}→山（−{COST_RAISE} 資金）"
        )
        return "ok"

    def afforest(self, i: int, j: int) -> str:
        """植林：空平地→森（新林 TREE_MIN 本）。"""
        if not self.can_afforest(i, j):
            if self.monster_at(i, j) is not None:
                return "此格有怪獸，無法植林"
            return "只能在空的平地上植林"
        if self.funds < COST_AFFOREST:
            return f"資金不足（植林需要 {COST_AFFOREST}）"
        self.funds -= COST_AFFOREST
        self.cells[i][j] = Cell("forest", trees=TREE_MIN)
        self._log(
            f"回合 {self.turn}：植林 ({i},{j}) → 森（{TREE_MIN}本）"
            f"（−{COST_AFFOREST} 資金）"
        )
        return "ok"

    def harvest(self, i: int, j: int) -> str:
        """伐採：森→平地；木材瞬售成資金（不入庫）。"""
        if not self.can_harvest(i, j):
            if self.monster_at(i, j) is not None:
                return "此格有怪獸，無法伐採"
            return "只能伐採森林"
        c = self.cell(i, j)
        trees = clamp_trees(c.trees if c.trees > 0 else TREE_MIN)
        sold = timber_funds(trees)
        c.terrain = "grass"
        c.building = None
        c.trees = 0
        self.funds += sold
        self._log(
            f"回合 {self.turn}：伐採 ({i},{j}) 森（{trees}本）→平地"
            f"（木材瞬售 +{sold} 資金）"
        )
        return "ok"

    def fire_missile(self, i: int, j: int) -> str:
        """飛彈 stub：對選格發射；有飛彈基地則較便宜。命中怪獸則擊破。

        落空且不在防衛範圍：空的荒地／平地→彈坑（扁平頂面）。
        防衛設施周圍：落空飛彈的附帶傷害無效（地形不變）。
        森／山／溫泉山與海域不因落空改寫。村／町／都市是建築，所在平地仍會變彈坑。
        紙糊假設施易毀：著彈格有紙糊則拆除（真防衛不受直擊拆除）。
        """
        cost = self.missile_cost()
        if self.funds < cost:
            return f"資金不足（飛彈需要 {cost}）"
        self.funds -= cost

        if self.undersea_base_count() > 0 and self.building_count("missile_base") > 0:
            base_note = "（有飛彈／海底基地）"
        elif self.undersea_base_count() > 0:
            base_note = "（有海底基地）"
        elif self.has_missile_base():
            base_note = "（有飛彈基地）"
        else:
            base_note = ""
        c = self.cell(i, j)
        decoy_hit = c.building == "decoy"
        if decoy_hit:
            c.building = None

        m = self.monster_at(i, j)
        if m is not None:
            from .monster_cost import monster_hardened

            if monster_hardened(m.kind, int(self.turn)):
                self._log(
                    f"回合 {self.turn}：飛彈打在硬化的{m.label()}上 ({i},{j})"
                    f"{base_note}（−{cost} 資金，怪獸仍在）"
                )
                return "ok"
        if m is None:
            if decoy_hit:
                self._log(
                    f"回合 {self.turn}：飛彈拆毀紙糊假設施 ({i},{j}){base_note}"
                    f"（−{cost} 資金）"
                )
                return "ok"
            # Miss: near defense → no collateral. Else plain land becomes 彈坑.
            if self.protected_by_defense(i, j):
                self._log(
                    f"回合 {self.turn}：飛彈落空於 ({i},{j}){base_note}"
                    f" — 防衛設施無效化附帶傷害（−{cost} 資金）"
                )
            else:
                crater_note = ""
                # 荒地／平地 only. 森／山／溫泉山 and water keep their own rules.
                if c.terrain in ("dirt", "grass"):
                    prev = TERRAIN[c.terrain]["label"]
                    c.terrain = "crater"
                    c.trees = 0
                    crater_note = f" — {prev}→彈坑"
                self._log(
                    f"回合 {self.turn}：飛彈落空於 ({i},{j}){base_note}"
                    f"{crater_note}（−{cost} 資金）"
                )
            return "ok"
        m.hp -= 1
        if m.hp <= 0:
            self.monsters = [x for x in self.monsters if x is not m]
            self.funds += MONSTER_REWARD
            self._log(
                f"回合 {self.turn}：飛彈擊破 ({i},{j}) 的{m.label()}{base_note}"
                f"（−{cost}／殘骸 +{MONSTER_REWARD} 資金）"
            )
        else:
            self._log(
                f"回合 {self.turn}：飛彈命中 ({i},{j}) 的{m.label()}{base_note}"
                f"（HP→{m.hp}，−{cost} 資金）"
            )
        return "ok"

    def wait_monster(self) -> str:
        """觀望／待機：本回合不攻擊怪獸（怪獸下回合會行動）。"""
        if not self.monsters:
            return "島上沒有怪獸"
        labels = "、".join(
            f"{m.label()}({m.i},{m.j})" for m in self.monsters
        )
        self._log(f"回合 {self.turn}：對怪獸觀望（{labels}）— 未發射飛彈")
        return "ok"

    def spawn_monster(
        self,
        i: Optional[int] = None,
        j: Optional[int] = None,
        kind: str = "inora",
    ) -> Optional[Monster]:
        """Place a color-block monster on land (tests / forced events).

        ``kind`` names a row in the SQL ``monsters`` table. The hourly spawn
        rolls the kind first (``_maybe_spawn_monster``), so forcing one by hand
        stays predictable for tests and the log still names whoever it is.
        """
        from .monster_cost import kind_hp

        if len(self.monsters) >= MAX_MONSTERS:
            return None
        if kind not in MONSTERS:
            kind = "inora"
        if i is None or j is None:
            land = self._spawn_candidate_cells()
            if not land:
                return None
            i, j = random.choice(land)
        if not self.is_land(i, j) or self.monster_at(i, j) is not None:
            return None
        m = Monster(kind=kind, i=i, j=j, hp=kind_hp(kind, int(MONSTERS[kind]["hp"])))
        self.monsters.append(m)
        blurb = m.blurb()
        self._log(
            f"回合 {self.turn}：怪獸出現！{m.label()} 色塊於 ({i},{j})"
            + (f"（{blurb}）" if blurb else "")
        )
        return m

    def _monster_spawn_chance(self) -> float:
        """Hourly chance a monster appears, from the constants table."""
        min_turn, min_pop = _monster_gates()
        if self.population < min_pop or self.turn < min_turn:
            return 0.0
        if len(self.monsters) >= MAX_MONSTERS:
            return 0.0
        chance = MONSTER_BASE_CHANCE + self.land_count() * MONSTER_CHANCE_PER_LAND
        chance = min(MONSTER_MAX_CHANCE, chance)
        # Any 防衛設施 covering land → lower island spawn pressure (simple).
        if self.defense_positions():
            chance *= DEFENSE_SPAWN_FACTOR
        # 生效中 policies, then the on-duty secretary's radar.
        chance *= self.policy_spawn_factor()
        chance *= self.secretary_spawn_factor()
        return min(MONSTER_MAX_CHANCE, max(0.0, chance))

    def _spawn_candidate_cells(self) -> List[Coord]:
        """Land cells for monster spawn; prefer cells not under defense cover."""
        land = [
            (x, y)
            for x in range(self.size)
            for y in range(self.size)
            if self.is_land(x, y) and self.monster_at(x, y) is None
        ]
        open_land = [(x, y) for x, y in land if not self.protected_by_defense(x, y)]
        return open_land if open_land else land

    def _stomp_cost(self, c, i: int, j: int, monster: Monster, target: str) -> List[str]:
        """Charge the SQL stomp cost for one footfall and describe it.

        A stomp always costs something: the tables give every target at least
        one guaranteed row, and the amount grows with the island's size and how
        much is already built on it. Returns the note to log, or nothing when
        the tables would not land a single point (an island already at zero).
        """
        from .monster_cost import apply_stomp_cost, cost_text

        landed = apply_stomp_cost(self, c, target, monster.kind)
        text = cost_text(landed)
        if not text:
            return []
        if c.building:
            # Only a building that is still standing can show it later.
            c.struck_cost = text
        return [f"{monster.label()}踐踏 ({i},{j})；{text}"]

    def _stomp_cell(self, i: int, j: int, monster: Monster) -> List[str]:
        """Monster steps onto a land cell: clear building, land → 荒地.

        防衛設施：踩到則自爆清怪；周圍 2 格則有機率減免踩踏傷害。
        每一次踩踏都照 ``monster_stomp_effects`` 扣實質損失：方針建築不會被
        拆，但要付修繕費、糧食被糟蹋、運氣不好掉一級。
        """
        from .monster_cost import (
            TARGET_FACILITY,
            TARGET_LAND,
            TARGET_MONUMENT,
            TARGET_PLAIN,
            TARGET_SAVED,
            target_for_cell,
        )

        notes: List[str] = []
        c = self.cell(i, j)

        # Catalog: stepping on 防衛施設 → self-destruct clears the monster.
        if c.building == "defense":
            c.building = None
            if c.terrain in LAND_TERRAINS and c.terrain != "dirt":
                c.terrain = "dirt"
            c.trees = 0
            self.monsters = [x for x in self.monsters if x is not monster]
            notes.append(
                f"{monster.label()}踩到防衛設施！自爆清除 ({i},{j})"
            )
            notes.extend(self._stomp_cost(c, i, j, monster, TARGET_PLAIN))
            return notes

        # 紙糊假設施：踩毀但不自爆清怪（嚇阻無效）.
        if c.building == "decoy":
            c.building = None
            if c.terrain in LAND_TERRAINS and c.terrain != "dirt":
                c.terrain = "dirt"
            c.trees = 0
            notes.append(
                f"{monster.label()}踩穿紙糊假設施 ({i},{j}) — 毫無防衛效果"
            )
            notes.extend(self._stomp_cost(c, i, j, monster, TARGET_PLAIN))
            return notes

        # Catalog: 紀念碑抗怪獸踩踏（建物保留；格仍可被踏平為荒地以外的情況除外）.
        if c.building in MONSTER_PROOF_BUILDINGS:
            blabel = BUILDINGS[c.building]["label"]
            notes.append(
                f"{monster.label()}踩上{blabel} ({i},{j}) — 紀念碑屹立不搖"
            )
            notes.extend(self._stomp_cost(c, i, j, monster, TARGET_MONUMENT))
            return notes

        # Near defense: chance to shrug off stomp damage (simple nearby mitigation).
        if self.protected_by_defense(i, j) and random.random() < DEFENSE_STOMP_SAVE_CHANCE:
            notes.append(
                f"防衛設施減免傷害：{monster.label()}於 ({i},{j}) 未能毀壞"
            )
            notes.extend(self._stomp_cost(c, i, j, monster, TARGET_SAVED))
            return notes

        held = self._policy_hold_note(c, i, j, "怪獸")
        if held:
            notes.append(held)
            notes.extend(
                self._stomp_cost(
                    c,
                    i,
                    j,
                    monster,
                    target_for_cell(c, c.policy_spawn, c.building in MONSTER_PROOF_BUILDINGS),
                )
            )
            return notes

        had_building = c.building is not None
        if had_building:
            blabel = BUILDINGS[c.building]["label"]
            c.building = None
            notes.append(f"{monster.label()}踩毀{blabel} ({i},{j})")
        if c.terrain in LAND_TERRAINS and c.terrain != "dirt":
            prev = TERRAIN[c.terrain]["label"]
            if c.terrain == "forest" and c.trees:
                prev = f"森（{c.trees}本）"
            c.terrain = "dirt"
            c.trees = 0
            notes.append(f"{monster.label()}踏平 {prev}→荒地 ({i},{j})")
        elif not notes:
            notes.append(f"{monster.label()}踏過 ({i},{j})")
        notes.extend(
            self._stomp_cost(
                c, i, j, monster, TARGET_PLAIN if had_building else TARGET_LAND
            )
        )
        return notes

    def _advance_monsters(self) -> List[str]:
        """Existing monsters move, stomp, and leave when their stay is over.

        How far she wanders (``move_bp``) and how many turns she stays
        (``dwell_turns``) both come from the ``monsters`` row, so a slow
        wrecker and a quick gleaner behave differently without any branch here.
        """
        from .monster_cost import kind_extra_step_bp, kind_move_bp

        notes: List[str] = []
        for m in list(self.monsters):
            def _step(monster) -> bool:
                opts = [
                    (ni, nj)
                    for ni, nj in neighbors(monster.i, monster.j, self.size)
                    if self.is_land(ni, nj) and self.monster_at(ni, nj) is None
                ]
                move_bp = kind_move_bp(monster.kind)
                if opts and move_bp > 0 and random.random() * 10000 < move_bp:
                    ni, nj = random.choice(opts)
                    monster.i, monster.j = ni, nj
                    return True
                return False

            walked = _step(m)
            extra_bp = kind_extra_step_bp(m.kind)
            if extra_bp > 0 and random.random() * 10000 < extra_bp:
                if _step(m) and walked:
                    notes.append(f"{m.label()}連走兩格 ({m.i},{m.j})")
            notes.extend(self._stomp_cell(m.i, m.j, m))
            m.turns_on_map += 1
            stay = m.dwell_turns()
            if stay > 0 and m.turns_on_map >= stay:
                self.monsters = [x for x in self.monsters if x is not m]
                notes.append(f"{m.label()}待滿 {stay} 回合離島 ({m.i},{m.j})")
        return notes

    def _maybe_spawn_monster(self) -> List[str]:
        chance = self._monster_spawn_chance()
        if chance <= 0 or random.random() >= chance:
            return []
        from .monster_cost import _kind_rng, pick_kind

        kind = pick_kind(_kind_rng(int(self.sim_seed), int(self.turn)), self)
        m = self.spawn_monster(kind=kind)
        if m is None:
            return []
        # spawn_monster already logged; surface a short note for the turn dialog.
        return [f"怪獸出現！{m.label()} 於 ({m.i},{m.j})"]

    def _has_forest_neighbor(self, i: int, j: int) -> bool:
        """Adjacent 森 or 紀念碑 mitigates fire (catalog)；森仍減颱風."""
        return any(
            self.cell(ni, nj).terrain == "forest"
            or self.cell(ni, nj).building == "monument"
            for ni, nj in neighbors(i, j, self.size)
        )

    def _has_forest_for_typhoon(self, i: int, j: int) -> bool:
        """Typhoon mitigation stays 森-only (紀念碑只抑火災)."""
        return any(
            self.cell(ni, nj).terrain == "forest"
            for ni, nj in neighbors(i, j, self.size)
        )

    def _near_farm_or_settlement(self, i: int, j: int) -> bool:
        """Empty 平地 near 農場／公園 or 村／町／都市／溫泉村 can grow a village."""
        for ni, nj in neighbors(i, j, self.size):
            c = self.cell(ni, nj)
            if (
                c.building in ("farm", "park", "onsen_village")
                or c.building in SETTLEMENT_BUILDINGS
            ):
                return True
        return False

    def _near_onsen_mountain(self, i: int, j: int) -> bool:
        """Empty 平地 next to 溫泉山 can grow a 溫泉村 (building, not terrain)."""
        return any(
            self.cell(ni, nj).terrain == "onsen_mountain"
            for ni, nj in neighbors(i, j, self.size)
        )

    def _near_park(self, i: int, j: int) -> bool:
        """True if any neighbor has a 公園 (都市計畫生村加成)."""
        return any(
            self.cell(ni, nj).building == "park"
            for ni, nj in neighbors(i, j, self.size)
        )

    def _evolve_settlements(self) -> List[str]:
        """村／町／都市 building evolution on plain land near farms/parks (simplified).

        Grass beside 溫泉山 grows 溫泉村 (a building on grass) instead of 村.
        """
        notes: List[str] = []
        # Spawn: empty 平地 adjacent to farm/park/settlement → 村 (~20%/turn；近公園更高).
        # Grass beside 溫泉山 uses the same chance to place 溫泉村 and stays 平地.
        spawn_sites: List[Coord] = []
        onsen_sites: List[Coord] = []
        for i in range(self.size):
            for j in range(self.size):
                if self.monster_at(i, j) is not None:
                    continue
                c = self.cell(i, j)
                if c.terrain != "grass" or c.building is not None:
                    continue
                if self._near_onsen_mountain(i, j):
                    onsen_sites.append((i, j))
                elif self._near_farm_or_settlement(i, j):
                    spawn_sites.append((i, j))
        for i, j in onsen_sites:
            chance = SETTLEMENT_SPAWN_CHANCE
            if self._near_park(i, j):
                chance = min(1.0, chance + PARK_SETTLEMENT_SPAWN_BONUS)
            if random.random() >= chance:
                continue
            self.cell(i, j).building = "onsen_village"
            notes.append(f"溫泉山旁出現溫泉村 ({i},{j})")
        for i, j in spawn_sites:
            chance = SETTLEMENT_SPAWN_CHANCE
            if self._near_park(i, j):
                chance = min(1.0, chance + PARK_SETTLEMENT_SPAWN_BONUS)
            if random.random() >= chance:
                continue
            self.cell(i, j).building = "village"
            notes.append(f"平地出現村落 ({i},{j})")

        # Upgrade by island population thresholds (short-loop scaled).
        for i in range(self.size):
            for j in range(self.size):
                c = self.cell(i, j)
                if c.building == "village" and self.population >= VILLAGE_TO_TOWN_POP:
                    c.building = "town"
                    notes.append(f"村→町 ({i},{j})（人口 {self.population}）")
                elif c.building == "town" and self.population >= TOWN_TO_CITY_POP:
                    c.building = "city"
                    notes.append(f"町→都市 ({i},{j})（人口 {self.population}）")
        return notes

    def _grow_forests(self) -> List[str]:
        """Each 森 gains TREE_GROWTH_PER_TURN trees up to TREE_MAX."""
        grown = 0
        capped = 0
        for row in self.cells:
            for c in row:
                if c.terrain != "forest":
                    c.trees = 0
                    continue
                before = clamp_trees(c.trees if c.trees > 0 else TREE_MIN)
                after = clamp_trees(before + TREE_GROWTH_PER_TURN)
                c.trees = after
                if after > before:
                    grown += 1
                elif before >= TREE_MAX:
                    capped += 1
        if grown == 0 and capped == 0:
            return []
        parts = []
        if grown:
            parts.append(f"{grown} 片森各 +{TREE_GROWTH_PER_TURN}本")
        if capped:
            parts.append(f"{capped} 片已達上限 {TREE_MAX}")
        return ["林木生長：" + "；".join(parts)]

    def _policy_hold_note(self, cell: Cell, i: int, j: int, event: str) -> Optional[str]:
        """Log a hit on a SQL-placed building and leave the building up.

        Old map disasters (fire, typhoon, quake, tsunami, eruption) used to
        clear the cell. A building the idle sim placed stays unless a SQL
        ``disaster_effects`` row removes it. The note is what the log shows.
        """
        if not cell.policy_spawn or not cell.building or cell.building not in BUILDINGS:
            return None
        cell.struck = event
        label = BUILDINGS[cell.building]["label"]
        return f"{event}！{label}受創仍在 ({i},{j})"

    def _apply_disasters(self) -> List[str]:
        """Fire / typhoon / quake / tsunami stubs; forest／防波堤／衛星／研究所 mitigate some."""
        notes: List[str] = []
        sat = self._disaster_mitigation_factor()
        if self.satellite_active:
            notes.append("觀測衛星減災中（地震／海嘯／噴火）")
        if self.has_research_lab():
            notes.append("研究所減災中（地震／海嘯／噴火）")

        # Fire: 町／都市／工場／紙糊 → 荒地（鄰森／紀念碑則不易發生；紙糊易燃無減免；衛星不減火）
        for i in range(self.size):
            for j in range(self.size):
                c = self.cell(i, j)
                is_decoy = c.building == "decoy"
                flammable = (
                    c.building in ("town", "city", "factory")
                    or is_decoy
                )
                if not flammable:
                    continue
                chance = FIRE_BASE_CHANCE
                if is_decoy:
                    # 紙糊易毀：提高著火率且不受鄰森減免.
                    chance = min(1.0, FIRE_BASE_CHANCE * 3.0)
                elif self._has_forest_neighbor(i, j):
                    chance *= FOREST_FIRE_FACTOR
                if random.random() >= chance:
                    continue
                held = self._policy_hold_note(c, i, j, "火災")
                if held:
                    notes.append(held)
                    continue
                parts: List[str] = []
                if c.building is not None:
                    parts.append(BUILDINGS[c.building]["label"])
                    c.building = None
                if c.terrain in LAND_TERRAINS and c.terrain != "dirt":
                    parts.append(TERRAIN[c.terrain]["label"])
                    c.terrain = "dirt"
                    c.trees = 0
                label = "、".join(parts) if parts else "目標"
                notes.append(f"火災！{label}→荒地 ({i},{j})")

        # Typhoon: 農場 → 平地（清建築；鄰森則較耐；紀念碑／衛星不減颱風）
        for i in range(self.size):
            for j in range(self.size):
                c = self.cell(i, j)
                if c.building != "farm":
                    continue
                chance = TYPHOON_BASE_CHANCE
                from .season import current_season

                season = current_season(self)
                if season is not None and str(season["id"]) == "autumn":
                    chance *= 1.35
                weather = str(getattr(self, "weather", "") or "")
                if weather in ("cloudy", "rain"):
                    chance *= 1.25
                elif weather in ("clear", "snow"):
                    chance *= 0.55
                if self._has_forest_for_typhoon(i, j):
                    chance *= FOREST_TYPHOON_FACTOR
                if random.random() >= chance:
                    continue
                held = self._policy_hold_note(c, i, j, "颱風")
                if held:
                    notes.append(held)
                    continue
                c.building = None
                if c.terrain != "grass":
                    c.terrain = "grass"
                c.trees = 0
                notes.append(f"颱風！農場→平地 ({i},{j})")

        # Quake: 工場／採掘場／都市 → 荒地（stub；森不減震；衛星減）
        for i in range(self.size):
            for j in range(self.size):
                c = self.cell(i, j)
                quakable = c.building in ("city", "factory", "quarry")
                if not quakable:
                    continue
                if random.random() >= QUAKE_BASE_CHANCE * sat:
                    continue
                held = self._policy_hold_note(c, i, j, "地震")
                if held:
                    notes.append(held)
                    continue
                parts = []
                if c.building is not None:
                    parts.append(BUILDINGS[c.building]["label"])
                    c.building = None
                if c.terrain in LAND_TERRAINS and c.terrain != "dirt":
                    parts.append(TERRAIN[c.terrain]["label"])
                    c.terrain = "dirt"
                    c.trees = 0
                label = "、".join(parts) if parts else "目標"
                notes.append(f"地震！{label}→荒地 ({i},{j})")

        # Tsunami: coastal land facilities／settlements → 荒地（鄰海越多越險；防波堤／衛星減災）
        # Master off when TSUNAMI_BASE_CHANCE <= 0 (tests silence disasters this way).
        if TSUNAMI_BASE_CHANCE > 0:
            for i in range(self.size):
                for j in range(self.size):
                    c = self.cell(i, j)
                    if c.terrain not in LAND_TERRAINS:
                        continue
                    sea_n = self._sea_neighbor_count(i, j)
                    if sea_n <= 0:
                        continue
                    # 防波堤自身不受海嘯摧毀（防災設施）
                    if c.building == "breakwater":
                        continue
                    # Settlements are buildings now — any building is coastal-vulnerable.
                    vulnerable = c.building is not None
                    if not vulnerable:
                        continue
                    chance = (
                        TSUNAMI_BASE_CHANCE + sea_n * TSUNAMI_PER_SEA_NEIGHBOR
                    ) * sat
                    if self._has_breakwater_neighbor(i, j):
                        chance *= BREAKWATER_TSUNAMI_FACTOR
                    if random.random() >= chance:
                        continue
                    held = self._policy_hold_note(c, i, j, "海嘯")
                    if held:
                        notes.append(held)
                        continue
                    parts = []
                    if c.building is not None:
                        parts.append(BUILDINGS[c.building]["label"])
                        c.building = None
                    if c.terrain in LAND_TERRAINS and c.terrain != "dirt":
                        parts.append(TERRAIN[c.terrain]["label"])
                        c.terrain = "dirt"
                        c.trees = 0
                    label = "、".join(parts) if parts else "臨海設施"
                    notes.append(f"海嘯！{label}→荒地 ({i},{j})")

        # Volcano: one random land cell may become 山 (center stub; clears building).
        # 溫泉山 stays in the mountain family — it is not a fresh eruption target.
        land_cells = [
            (i, j)
            for i in range(self.size)
            for j in range(self.size)
            if self.is_land(i, j) and self.cell(i, j).terrain not in MOUNTAIN_FAMILY
        ]
        erupted: set = set()
        if land_cells and random.random() < VOLCANO_BASE_CHANCE * sat:
            vi, vj = random.choice(land_cells)
            c = self.cell(vi, vj)
            held = self._policy_hold_note(c, vi, vj, "噴火")
            erupted.add((vi, vj))
            if held:
                notes.append(held)
            else:
                prev = c.terrain
                cleared = c.building
                c.terrain = "mountain"
                c.building = None
                c.trees = 0
                detail = TERRAIN[prev]["label"]
                if cleared:
                    detail += f"／{BUILDINGS[cleared]['label']}"
                notes.append(f"噴火！{detail}→山 ({vi},{vj})")

        # 異變：火災／地震／海嘯／噴火都抽完之後，仍是普通山、且不是本回合新噴出的山。
        # 隨機抽在那些災害之後，不改火災／地震／海嘯／飛彈的結果。
        if ONSEN_MOUNTAIN_CHANCE > 0:
            for i in range(self.size):
                for j in range(self.size):
                    if (i, j) in erupted:
                        continue
                    c = self.cell(i, j)
                    if c.terrain != "mountain":
                        continue
                    if random.random() >= ONSEN_MOUNTAIN_CHANCE:
                        continue
                    c.terrain = "onsen_mountain"
                    notes.append(f"異變！山→溫泉山 ({i},{j})")

        return notes

    def _oilfield_income_and_depletion(self) -> List[str]:
        """海底油田被動產資；機率枯竭→海（定本枯竭 stub）."""
        notes: List[str] = []
        oilfields = self.terrain_count("oilfield")
        if oilfields <= 0:
            return notes
        gain = oilfields * FUNDS_PER_OILFIELD
        self.funds += gain
        notes.append(f"海底油田×{oilfields} 產資 +{gain}")
        depleted: List[Coord] = []
        for i in range(self.size):
            for j in range(self.size):
                if self.cell(i, j).terrain != "oilfield":
                    continue
                if random.random() >= OIL_DEPLETION_CHANCE:
                    continue
                self.cells[i][j] = Cell("sea")
                depleted.append((i, j))
        for i, j in depleted:
            notes.append(f"油田枯竭→海 ({i},{j})")
        return notes

    def civic_upkeep(self, gross_income: int = 0) -> int:
        """都市維護費：每小時從當回合總收入抽一個比例。

        Proportional to income, so it scales with the island automatically: a
        grown island always has something to spend on upkeep, and the share can
        never exceed what came in, so building stays funded.
        """
        from .simdb import constant_int

        share_bp = constant_int("civic_upkeep_income_bp", 0)
        if share_bp <= 0:
            return 0
        base = max(0, int(gross_income))
        cost = (base * share_bp) // 10000
        floor = constant_int("civic_upkeep_min", 0)
        return max(floor, cost)

    def _building_table_yields(self) -> Tuple[int, int]:
        """Passive per-turn (funds, food) from buildings that carry a table yield.

        Facility levels multiply the yield, so upgrading keeps paying off.
        """
        from .simdb import building_yield, constant_int

        step_bp = constant_int("upgrade_yield_bp", 0)
        funds = 0
        food = 0
        for row in self.cells:
            for cell in row:
                if not cell.building:
                    continue
                f, d, _score = building_yield(cell.building)
                if cell.level and step_bp:
                    mult = 10000 + step_bp * int(cell.level)
                    f = f * mult // 10000
                    d = d * mult // 10000
                funds += f
                food += d
        return funds, food

    def _building_table_score(self) -> int:
        """Island score from buildings, including the table score and levels."""
        from .simdb import building_yield, constant_int

        per_level = constant_int("upgrade_score_per_level", 0)
        total = 0
        for row in self.cells:
            for cell in row:
                if not cell.building:
                    continue
                total += building_yield(cell.building)[2]
                total += per_level * int(cell.level)
        return total

    def _building_table_upkeep(self) -> int:
        """Per-turn funds cost of buildings that carry a table upkeep."""
        from .simdb import building_upkeep

        total = 0
        for row in self.cells:
            for cell in row:
                if cell.building:
                    total += building_upkeep(cell.building)
        return total

    def war_spend_floor(self) -> int:
        return max(0, int(getattr(self, "_spend_floor", 0) or 0))

    def spendable_funds(self) -> int:
        return max(0, int(self.funds) - self.war_spend_floor())

    def take_funds(self, amount: int) -> int:
        """Spend up to ``amount`` without crossing the war funds floor."""
        spent = min(max(0, int(amount)), self.spendable_funds())
        self.funds = int(self.funds) - spent
        return spent

    def next_turn(self) -> List[str]:
        """Advance one turn: economy → forests → settlements → disasters → monsters."""
        notes: List[str] = []
        # 鄰島的下限由本島島際結算在 next_turn 之前寫上，這裡不能清掉。
        if str(self.island_id or "") == "home" and not getattr(self, "_skip_archipelago", False):
            from .relations import war_floors_for

            self._spend_floor, self._military_floor = war_floors_for(self, "home")
        else:
            self._spend_floor = max(0, int(getattr(self, "_spend_floor", 0) or 0))
            self._military_floor = max(0, int(getattr(self, "_military_floor", 0) or 0))
        # 開小時先做會影響本小時吃飯與怪獸的指令：提款、買糧、誘致、
        # 防衛自爆、飛彈或觀望。玩家快捷鍵仍可在結算之間手動做同一批事。
        from .commands import run_close_commands, run_open_commands

        from .events import apply_weather

        notes.extend(run_open_commands(self))
        notes.extend(apply_weather(self))
        farms = self.building_count("farm")
        factories = self.building_count("factory")
        quarries = self.building_count("quarry")

        (
            farm_labor,
            factory_labor,
            quarry_labor,
            farm_slots,
            factory_slots,
            quarry_slots,
        ) = assign_labor(self.population, farms, factories, quarries)
        notes.append(
            f"勞動：農場 {farm_labor}/{farm_slots}、"
            f"工場 {factory_labor}/{factory_slots}、"
            f"採掘場 {quarry_labor}/{quarry_slots}"
        )

        food_gain = scaled_yield(farms * FOOD_PER_FARM, farm_labor, farm_slots)
        factory_funds = scaled_yield(
            factories * FUNDS_PER_FACTORY, factory_labor, factory_slots
        )
        quarry_funds = scaled_yield(
            quarries * FUNDS_PER_QUARRY, quarry_labor, quarry_slots
        )
        # 發電廠：被動產資＋供電工場加產（電力 stub；無勞動）.
        power_plants = self.power_plant_count()
        power_funds = power_plants * FUNDS_PER_POWER_PLANT
        power_boost = 0
        if power_plants > 0 and factory_funds > 0:
            power_boost = int(factory_funds * POWER_FACTORY_BONUS)
            factory_funds += power_boost
        funds_gain = factory_funds + quarry_funds + power_funds
        # 基本稅收：每格陸地每回合的資金，沒有工場的組合也撐得住維護費.
        from .simdb import constant_int

        land_tax = constant_int("funds_per_land", 0) * self.land_count()
        # 季節循環：每格基本產出的倍率由 seasons 表決定（春＝不變）。
        from .season import scaled_yield as season_yield

        land_tax = season_yield(self, land_tax, "funds")
        funds_gain += land_tax
        # 晚期建築的被動產出（來自 buildings 表；舊建築這兩欄都是 0）.
        late_funds, late_food = self._building_table_yields()
        funds_gain += late_funds
        # 晚期設施的維持費：抵掉一部分收入，讓島的收支不只靠稅收。
        late_upkeep = self._building_table_upkeep()
        if late_upkeep:
            funds_gain -= late_upkeep
        # 養殖場：淺灘被動產糧（變體；無勞動）.
        aquafarms = self.aquafarm_count()
        aqua_food = aquafarms * FOOD_PER_AQUAFARM
        food_gain += aqua_food
        # 自給糧食：每格陸地的基本產量，讓沒有農場的方針組合也活得住.
        from .simdb import constant_int

        self_food = constant_int("food_per_land", 0) * self.land_count()
        self_food = season_yield(self, self_food, "food")
        food_gain += self_food
        food_gain += late_food
        food_need = max(0, (self.population // 500) * FOOD_PER_500_POP)
        if food_need == 0 and self.population > 0:
            food_need = MIN_FOOD_NEED

        funds_at_economy = self.funds
        self.food += food_gain
        bonus_food = self.secretary_food_bonus(food_gain) + self.greenhouse_food()
        if bonus_food:
            self.food += bonus_food
            notes.append(f"秘書與農業研發 糧食 +{bonus_food}")
        planned_gain = funds_gain
        if funds_gain >= 0:
            self.funds += funds_gain
        else:
            funds_gain = -self.take_funds(-funds_gain)
            if late_upkeep and funds_gain > planned_gain:
                late_upkeep = max(0, late_upkeep - (funds_gain - planned_gain))
        notes.append(
            f"農場×{farms} 產糧 +{food_gain - aqua_food - self_food - late_food}；"
            f"工場×{factories} 產資 +{factory_funds}；"
            f"採掘場×{quarries} 產資 +{quarry_funds}"
        )
        if aquafarms:
            notes.append(f"養殖場×{aquafarms} 產糧 +{aqua_food}")
        if self_food:
            notes.append(f"島上自給 糧食 +{self_food}（陸 {self.land_count()} 格）")
        if late_funds or late_food:
            bits = []
            if late_funds:
                bits.append(f"資金 +{late_funds}")
            if late_food:
                bits.append(f"糧食 +{late_food}")
            notes.append(f"晚期設施 產出 {'、'.join(bits)}")
        if late_upkeep:
            notes.append(f"晚期設施 維持費 資金 -{late_upkeep}")
        if power_plants:
            bits = f"（含工場供電 +{power_boost}）" if power_boost else ""
            notes.append(f"發電廠×{power_plants} 產資 +{power_funds}{bits}")
        if land_tax:
            notes.append(f"陸地稅收 資金 +{land_tax}（陸 {self.land_count()} 格）")

        # 海底油田：被動產資（無勞動）＋枯竭機率.
        notes.extend(self._oilfield_income_and_depletion())

        # 觀光收入（空港／酒店／賭場／遊樂園；依人口加碼）.
        airports = self.airport_count()
        hotels = self.hotel_count()
        casinos = self.casino_count()
        amusements = self.amusement_park_count()
        tour_gain = tourism_funds(
            airports,
            self.population,
            hotels=hotels,
            casinos=casinos,
            amusement_parks=amusements,
        )
        if tour_gain > 0:
            self.funds += tour_gain
            tour_bits = []
            if airports:
                tour_bits.append(f"空港×{airports}")
            if hotels:
                tour_bits.append(f"酒店×{hotels}")
            if casinos:
                tour_bits.append(f"賭場×{casinos}")
            if amusements:
                tour_bits.append(f"遊樂園×{amusements}")
            notes.append(f"{'／'.join(tour_bits)} 觀光收入 +{tour_gain}")

        # 顧問與成就的每回合加成：走 SQL 的 advisor_effects／achievements 百分比，
        # 對當回合的稅收＋自給＋晚期產出取整，並在歷史記錄寫出處。
        from .advisor import apply_hourly_bonus

        notes.extend(apply_hourly_bonus(self))

        # Secretary efficiency is a cut of the funds gained this turn, then upkeep.
        gained = self.funds - funds_at_economy
        efficiency = self.secretary_efficiency_bonus(gained)
        if efficiency:
            self.funds += efficiency
            notes.append(f"秘書政務效率 +{efficiency}")
        upkeep = self.secretary_upkeep()
        if upkeep:
            if upkeep < 0:
                upkeep = -self.take_funds(-upkeep)
            else:
                self.funds += upkeep
            if upkeep:
                notes.append(f"秘書維護 {upkeep}")

        # 都市維護費：抽當回合總收入的一個比例。島越大收入越高，維護費
        # 也越高，所以後期資金不會停在流動上限，也不會被抽到破產。
        gross = max(0, self.funds - funds_at_economy)
        civic = self.civic_upkeep(gross)
        if civic:
            civic = self.take_funds(civic)
            if civic:
                notes.append(f"都市維護費 資金 -{civic}")

        # 流動資金軟上限：有銀行緩衝／無銀行捨棄.
        notes.extend(self._apply_funds_cap())

        # 誘致活動：本回合消耗標記；僅餵飽時生效；有空港再加 inbound.
        attract_bonus = 0
        if self.attract_pending:
            attract_bonus = ATTRACT_POP_BONUS
            if airports > 0:
                attract_bonus += ATTRACT_AIRPORT_EXTRA * airports
            self.attract_pending = False
            notes.append(f"誘致活動生效（人口加成 +{attract_bonus}）")

        if self.food >= food_need:
            self.food -= food_need
            notes.append(f"人口 {self.population} 消耗糧食 −{food_need}")
            # Soft population stub: fed + farms/land → gentle growth.
            # 紀念碑／神社／公園安穩＋誘致：輕量人口加成.
            growth = 0
            happy = self.happiness_bonus()
            if farms > 0 or self.land_count() >= 7 or happy > 0 or attract_bonus > 0:
                growth = random.randint(0, 20) + farms * 5 + happy + attract_bonus
            # 糧食供給決定人口上限：需求超過產量就不再長人。
            ceiling = self._food_supported_pop(food_gain)
            room = max(0, ceiling - self.population)
            if growth > room:
                growth = room
            before_pop = self.population
            self.population = min(20000, self.population + growth)
            landed = self.population - before_pop
            if landed:
                bits = []
                if happy:
                    bits.append(f"安穩 +{happy}")
                if attract_bonus:
                    bits.append(f"誘致 +{attract_bonus}")
                if bits:
                    notes.append(
                        f"人口 stub +{landed}（含{'／'.join(bits)}）"
                        f" → {self.population}"
                    )
                else:
                    notes.append(f"人口 stub +{landed} → {self.population}")
        else:
            starved = self.food
            self.food = 0
            before_pop = self.population
            loss = max(10, self.population // 10)
            self.population = max(0, self.population - loss)
            landed = before_pop - self.population
            notes.append(
                f"糧食不足（僅 {starved}）！糧食 −{starved}、人口 −{landed} → {self.population}"
            )
            if attract_bonus:
                notes.append("誘致活動因糧食不足未能增人")
            from .events import apply_famine_ruin

            notes.extend(apply_famine_ruin(self))

        # Forest growth (catalog +100本／回合，上限 TREE_MAX).
        notes.extend(self._grow_forests())

        # Settlement growth / tier upgrades (local-first color-block terrains).
        notes.extend(self._evolve_settlements())

        # Disaster stubs (fire / typhoon / quake).
        notes.extend(self._apply_disasters())
        from .events import apply_terrain_events

        notes.extend(apply_terrain_events(self))

        # Monster phase: existing monsters act; otherwise chance to appear.
        if self.monsters:
            notes.extend(self._advance_monsters())
        else:
            notes.extend(self._maybe_spawn_monster())

        # Island score snapshot for status/log (順位／國威簡易統計).
        score = self.island_score()
        monuments = self.monument_count()
        shrines = self.shrine_count()
        parks = self.park_count()
        airports_n = self.airport_count()
        rockets_n = self.rocket_base_count()
        hotels_n = self.hotel_count()
        casinos_n = self.casino_count()
        univ_n = self.university_count()
        lab_n = self.research_lab_count()
        aqua_n = self.aquafarm_count()
        amuse_n = self.amusement_park_count()
        power_n = self.power_plant_count()
        undersea_n = self.undersea_base_count()
        score_bits = []
        if monuments:
            score_bits.append(f"紀念碑×{monuments}")
        if shrines:
            score_bits.append(f"神社×{shrines}")
        if parks:
            score_bits.append(f"公園×{parks}")
        if airports_n:
            score_bits.append(f"空港×{airports_n}")
        if rockets_n:
            score_bits.append(f"ロケット基地×{rockets_n}")
        if self.satellite_active:
            score_bits.append("觀測衛星")
        if hotels_n:
            score_bits.append(f"酒店×{hotels_n}")
        if casinos_n:
            score_bits.append(f"賭場×{casinos_n}")
        if univ_n:
            score_bits.append(f"大學×{univ_n}")
        if lab_n:
            score_bits.append(f"研究所×{lab_n}")
        if aqua_n:
            score_bits.append(f"養殖場×{aqua_n}")
        if amuse_n:
            score_bits.append(f"遊樂園×{amuse_n}")
        if power_n:
            score_bits.append(f"發電廠×{power_n}")
        if undersea_n:
            score_bits.append(f"海底基地×{undersea_n}")
        notes.append(
            f"島分數 {score}"
            + (f"（{'／'.join(score_bits)}）" if score_bits else "")
        )
        notes.extend(self.collect_achievements())
        notes.extend(self.advance_policies())
        notes.extend(self.advance_research())
        notes.extend(self.advance_secretary())
        self.scan_codex()
        from .autonomy import run_autonomous_turn

        notes.extend(run_autonomous_turn(self))
        # 方針建設先用這一小時的資金，之後再決定研發、建設、地形、移除、
        # 貿易、存款、火箭，避免自主花費把晚期方針建築卡在資金門外。
        notes.extend(run_close_commands(self))
        # 顧問每小時給一句建議，依結算後的實際狀態挑（糧食見底、資金過剩、
        # 設施等級低、災害頻繁、土地不足…）。語句本身在 SQL。
        from .advisor import hourly_advice

        notes.extend(hourly_advice(self))
        # 鄰島自主過回合、關係漂移、交惡後互相攻擊。玩家不下攻擊令。
        from .relations import run_archipelago

        notes.extend(run_archipelago(self))
        from .events import apply_friendly_trade

        notes.extend(apply_friendly_trade(self))
        self.dialogue_dismissed = ""

        self.turn += 1
        for n in notes:
            # spawn_monster already wrote its own log line; avoid duplicate.
            if n.startswith("怪獸出現"):
                continue
            self._log(f"回合 {self.turn - 1}→{self.turn}：{n}")
        return notes

    def list_comments(self) -> List[GuestbookEntry]:
        return list(self.comments)

    def add_comment(self, name: str, text: str) -> str:
        """Post a visitor guestbook message. Returns 'ok' or an error string."""
        clean_name = (name or "").strip()
        clean_text = (text or "").strip()
        if not clean_name:
            return "請輸入名字"
        if not clean_text:
            return "請輸入留言"
        if len(clean_name) > MAX_GUEST_NAME:
            return f"名字過長（最多 {MAX_GUEST_NAME} 字）"
        if len(clean_text) > MAX_GUEST_TEXT:
            return f"留言過長（最多 {MAX_GUEST_TEXT} 字）"
        entry = GuestbookEntry(
            id=uuid.uuid4().hex[:12],
            name=clean_name,
            text=clean_text,
            at=_utc_now_iso(),
        )
        self.comments.append(entry)
        if len(self.comments) > MAX_GUEST_COMMENTS:
            self.comments = self.comments[-MAX_GUEST_COMMENTS:]
        tip = 0
        if self.has_airport() or self.has_hotel():
            tip = VISITOR_TIP_FUNDS
            self.funds += tip
            hub = "空港" if self.has_airport() else "酒店"
            self._log(
                f"訪客留言：{clean_name}（{hub}觀光小費 +{tip}）"
            )
        else:
            self._log(f"訪客留言：{clean_name}")
        return "ok"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": SAVE_VERSION,
            "id": self.island_id,
            "name": self.name,
            "player_name": self.player_name,
            "created_at": self.created_at,
            "size": self.size,
            "turn": self.turn,
            "funds": self.funds,
            "food": self.food,
            "population": self.population,
            "bank_deposit": int(self.bank_deposit),
            "attract_pending": bool(self.attract_pending),
            "satellite_active": bool(self.satellite_active),
            "policy": self.policy_key(),
            "policies": [
                {"id": pid, "turns": int(turns)} for pid, turns in self.policy_orders
            ],
            "achievements": list(self.achievements),
            "secretaries": [sec.to_dict() for sec in self.secretaries],
            "active_secretary": self.active_secretary_id,
            "secretary_slots": int(self.secretary_slots),
            "advisor": self.advisor_id,
            "advisor_advice_key": self.advisor_advice_key,
            "advisor_advice_text": self.advisor_advice_text,
            "advisor_duty": {str(k): int(v) for k, v in self.advisor_duty.items()},
            "advisor_event_log": [int(x) for x in self.advisor_event_log[-200:]],
            "advisor_score": int(self.advisor_score),
            "disaster_turns": [int(t) for t in self.disaster_turns[-200:]],
            "research": {key: int(value) for key, value in self.research.items()},
            "dialogue_dismissed": self.dialogue_dismissed,
            "direction_primary": self.direction_primary,
            "direction_secondary": self.direction_secondary,
            "sim_seed": int(self.sim_seed),
            "last_settled_at": self.last_settled_at,
            "military": int(self.military),
            "codex": list(self.codex),
            "cells": [[c.to_dict() for c in row] for row in self.cells],
            "log": list(self.log[-40:]),
            "history": list(self.history[-HISTORY_CAP:]),
            "comments": [c.to_dict() for c in self.comments],
            "monsters": [m.to_dict() for m in self.monsters],
            "neighbors": dict(self.neighbors or {})
            if str(self.island_id or "home") == "home"
            else {},
            "relations": {str(k): int(v) for k, v in dict(self.relations or {}).items()}
            if str(self.island_id or "home") == "home"
            else {},
            "relation_bands": {
                str(k): str(v) for k, v in dict(self.relation_bands or {}).items()
            }
            if str(self.island_id or "home") == "home"
            else {},
            "relation_cooldowns": {
                str(k): int(v) for k, v in dict(self.relation_cooldowns or {}).items()
            }
            if str(self.island_id or "home") == "home"
            else {},
            "pair_relations": {
                str(k): int(v) for k, v in dict(self.pair_relations or {}).items()
            }
            if str(self.island_id or "home") == "home"
            else {},
            "pair_bands": {
                str(k): str(v) for k, v in dict(self.pair_bands or {}).items()
            }
            if str(self.island_id or "home") == "home"
            else {},
            "pair_cooldowns": {
                str(k): int(v) for k, v in dict(self.pair_cooldowns or {}).items()
            }
            if str(self.island_id or "home") == "home"
            else {},
            "weather": str(self.weather or ""),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "IslandState":
        size = int(data.get("size") or GRID_SIZE)
        raw_cells = data.get("cells")
        parsed: List[List[Cell]] = []
        ok = isinstance(raw_cells, list) and len(raw_cells) == size
        if ok:
            for row in raw_cells:
                if not isinstance(row, list) or len(row) != size:
                    ok = False
                    break
                parsed.append(
                    [
                        Cell.from_dict(c if isinstance(c, dict) else {})
                        for c in row
                    ]
                )
        raw_id = data.get("id") or data.get("island_id") or "home"
        raw_deposit = data.get("bank_deposit")
        raw_attract = data.get("attract_pending")
        raw_sat = data.get("satellite_active")
        raw_player = data.get("player_name") or data.get("owner_name") or ""
        raw_created = data.get("created_at") or data.get("created") or ""
        raw_policy = str(data.get("policy") or "")
        if raw_policy not in _LEGACY_POLICIES:
            raw_policy = ""
        raw_orders = _parse_policy_orders(data.get("policies"))
        raw_achievements = [
            str(item)
            for item in (data.get("achievements") or [])
            if str(item) in all_achievement_ids()
        ]
        raw_advisor = str(data.get("advisor") or "")
        raw_advice_key = str(data.get("advisor_advice_key") or "")
        raw_advice_text = str(data.get("advisor_advice_text") or "")
        raw_advisor_duty: Dict[str, int] = {}
        raw_duty = data.get("advisor_duty")
        if isinstance(raw_duty, dict):
            for key, value in raw_duty.items():
                try:
                    raw_advisor_duty[str(key)] = max(0, int(value))
                except (TypeError, ValueError):
                    continue
        raw_event_log: List[int] = []
        raw_event_ids = data.get("advisor_event_log")
        if isinstance(raw_event_ids, list):
            for item in raw_event_ids:
                try:
                    raw_event_log.append(int(item))
                except (TypeError, ValueError):
                    continue
        try:
            raw_advisor_score = int(data.get("advisor_score") or 0)
        except (TypeError, ValueError):
            raw_advisor_score = 0
        raw_disaster_turns: List[int] = []
        for item in data.get("disaster_turns") or []:
            try:
                raw_disaster_turns.append(int(item))
            except (TypeError, ValueError):
                continue
        raw_secretaries = _parse_secretaries(data.get("secretaries"))
        raw_active = str(data.get("active_secretary") or "")
        try:
            raw_slots = int(data.get("secretary_slots") or SECRETARY_SLOT_START)
        except (TypeError, ValueError):
            raw_slots = SECRETARY_SLOT_START
        raw_research = _parse_research(data.get("research"))
        raw_dismissed = str(data.get("dialogue_dismissed") or "")
        raw_primary = str(data.get("direction_primary") or "")
        raw_secondary = str(data.get("direction_secondary") or "")
        try:
            raw_seed = int(data.get("sim_seed") or 0)
        except (TypeError, ValueError):
            raw_seed = 0
        raw_settled = str(data.get("last_settled_at") or "").strip()
        try:
            raw_military = int(data.get("military") or 0)
        except (TypeError, ValueError):
            raw_military = 0
        raw_codex = data.get("codex") if isinstance(data.get("codex"), list) else []
        raw_neighbors = data.get("neighbors") if isinstance(data.get("neighbors"), dict) else {}
        raw_relations: Dict[str, int] = {}
        if isinstance(data.get("relations"), dict):
            for key, value in data.get("relations").items():
                try:
                    raw_relations[str(key)] = int(value)
                except (TypeError, ValueError):
                    continue
        raw_bands: Dict[str, str] = {}
        if isinstance(data.get("relation_bands"), dict):
            for key, value in data.get("relation_bands").items():
                raw_bands[str(key)] = str(value)
        raw_cool: Dict[str, int] = {}
        if isinstance(data.get("relation_cooldowns"), dict):
            for key, value in data.get("relation_cooldowns").items():
                try:
                    raw_cool[str(key)] = max(0, int(value))
                except (TypeError, ValueError):
                    continue
        raw_pair_rel: Dict[str, int] = {}
        if isinstance(data.get("pair_relations"), dict):
            for key, value in data.get("pair_relations").items():
                try:
                    raw_pair_rel[str(key)] = int(value)
                except (TypeError, ValueError):
                    continue
        raw_pair_bands: Dict[str, str] = {}
        if isinstance(data.get("pair_bands"), dict):
            for key, value in data.get("pair_bands").items():
                raw_pair_bands[str(key)] = str(value)
        raw_pair_cool: Dict[str, int] = {}
        if isinstance(data.get("pair_cooldowns"), dict):
            for key, value in data.get("pair_cooldowns").items():
                try:
                    raw_pair_cool[str(key)] = max(0, int(value))
                except (TypeError, ValueError):
                    continue
        state = cls(
            size=size,
            turn=int(data.get("turn") or 1),
            funds=int(data.get("funds") if data.get("funds") is not None else START_FUNDS),
            food=int(data.get("food") if data.get("food") is not None else START_FOOD),
            population=int(
                data.get("population")
                if data.get("population") is not None
                else START_POP
            ),
            bank_deposit=int(raw_deposit) if raw_deposit is not None else 0,
            attract_pending=bool(raw_attract) if raw_attract is not None else False,
            satellite_active=bool(raw_sat) if raw_sat is not None else False,
            name=str(data.get("name") or "箱庭島"),
            player_name=str(raw_player).strip() or "島主",
            created_at=str(raw_created).strip(),
            policy=raw_policy,
            policy_orders=raw_orders,
            achievements=raw_achievements,
            secretaries=raw_secretaries,
            active_secretary_id=raw_active,
            secretary_slots=raw_slots,
            advisor_id=raw_advisor,
            advisor_advice_key=raw_advice_key,
            advisor_advice_text=raw_advice_text,
            advisor_duty=raw_advisor_duty,
            advisor_event_log=raw_event_log,
            advisor_score=raw_advisor_score,
            disaster_turns=raw_disaster_turns,
            research=raw_research,
            dialogue_dismissed=raw_dismissed,
            direction_primary=raw_primary,
            direction_secondary=raw_secondary,
            sim_seed=raw_seed,
            last_settled_at=raw_settled,
            military=raw_military,
            codex=list(raw_codex),
            cells=parsed if ok else [],
            log=[str(x) for x in (data.get("log") or [])][-80:],
            history=_parse_history(data),
            comments=_parse_comments(data.get("comments")),
            monsters=_parse_monsters(data.get("monsters"), size),
            island_id=str(raw_id).strip() or "home",
            neighbors=dict(raw_neighbors),
            relations=raw_relations,
            relation_bands=raw_bands,
            relation_cooldowns=raw_cool,
            pair_relations=raw_pair_rel,
            pair_bands=raw_pair_bands,
            pair_cooldowns=raw_pair_cool,
            weather=str(data.get("weather") or ""),
        )
        # Drop monsters that somehow landed on non-land (corrupt save).
        state.monsters = [
            m for m in state.monsters if state.is_land(m.i, m.j)
        ]
        return state

    @classmethod
    def new_game(cls, island_id: str = "home", name: str = "箱庭島") -> "IslandState":
        return cls(island_id=island_id, name=name)
