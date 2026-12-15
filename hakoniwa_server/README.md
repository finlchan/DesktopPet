# 箱庭島 NAS server (v1)

FastAPI + Docker for single-player island state on a LAN / NAS.

Auth is a stub: leave `HAKONIWA_API_KEY` empty for open LAN, or set it and send `X-API-Key`.

## Endpoints

| Method | Path | Notes |
|--------|------|--------|
| GET | `/health` | Liveness (no auth) |
| GET | `/api/v1/island` | Full island JSON |
| PUT | `/api/v1/island` | Replace island |
| POST | `/api/v1/island/reset` | New central-7 island |
| POST | `/api/v1/island/place` | `{i,j,kind}` farm/factory/…/airport/rocket_base/hotel/casino/university/research_lab/undersea_base |
| POST | `/api/v1/island/excavate` | `{i,j}` 掘削／探油 |
| POST | `/api/v1/island/remove` | `{i,j}` |
| POST | `/api/v1/island/turn` | One turn on demand. **Not the play path** |
| POST | `/api/v1/island/direction` | `{primary, secondary}` on the live island; does not advance the hour |
| POST | `/api/v1/island/landfill` | `{i,j}` |
| POST | `/api/v1/island/level` | `{i,j}` |
| POST | `/api/v1/island/afforest` | `{i,j}` |
| POST | `/api/v1/island/harvest` | `{i,j}` 伐採 |
| POST | `/api/v1/island/export` | `{lots}` 貿易輸出（需港灣／造船所） |
| POST | `/api/v1/island/attract` | 誘致活動（定本 1000；下回合人口加成） |
| GET | `/api/v1/island/comments` | Visitor guestbook list (home) |
| POST | `/api/v1/island/comments` | `{name,text}` leave a message (home) |
| GET | `/api/v1/islands` | Tourism catalog (home + demos) |
| GET | `/api/v1/islands/{id}` | Full island JSON by id |
| GET | `/api/v1/islands/{id}/comments` | Guestbook for that island |
| POST | `/api/v1/islands/{id}/comments` | `{name,text}` leave a message |

Empty catalogs seed two demo islands (`demo-coral`, `demo-pine`). Home stays at `/api/v1/island`.

## Hourly settle

The process settles the home island **once per hour**. On startup the lifespan applies every missed hour (capped at 168), then sleeps until `last_settled_at + 3600s` and runs the SQL sim: primary policy in full, secondary at 50%, at most one spawn into the codex, at most one disaster, and a log line.

`GET /health` includes `settle_interval_sec`, `seconds_until_settle`, `last_settled_at`, and `turn`.

Desktop Pet does not ask the player to advance. Connected, the 箱庭島 window polls `GET /api/v1/island` about once a minute and refreshes the status and log. Offline, that window runs the same `settle_due` clock on the local JSON, including hours that passed while it was closed. A connected client does not also settle locally, so one hour is not applied twice.

Gameplay rules match the Desktop Pet `hakoniwa` package (色塊佔位 · 箱庭斜視 client).

## Run on NAS

```bash
cd hakoniwa_server
docker compose up -d --build
# → http://<nas-ip>:8787/health
```

Data persists in the `hakoniwa-data` volume (`/data/island.json` + `/data/islands/*.json`).

## Dev (no Docker)

```bash
pip install -r hakoniwa_server/requirements.txt
HAKONIWA_DATA_DIR=./Data/hakoniwa_server python -m hakoniwa_server
```
