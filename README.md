# sismo-api

Backend and simulator for **Sismo**, a multi-source monitoring platform for Mount Cameroon.
It takes in seismic station picks, seismoscope records and citizen reports, and fuses them into located events with an explainable confidence score.

The frontend lives in the separate `sismo-web` repo. This API does **not** serve it. It allows the frontend's origin through CORS (`FRONTEND_URL`).

> All station feeds, seismoscope records and simulator reports are **SIMULATED**. Each row carries `simulated: true`.

## Status: milestone M2

| Works | Not yet |
|---|---|
| All ingest endpoints (picks, heartbeat, seismoscope JSON + CSV, reports, sensor trigger) | WebSocket `/ws/live`, Story mode, `story_step` / `analyst_notification` broadcast (M3) |
| Fusion engine runs on every input: normalize, associate, locate, intensity check, filters, confidence, explain, trust | SMS / USSD endpoints, `/lowband` (M4) |
| `GET /api/events`, `/api/events/{id}` (with linked inputs), `/api/events/{id}/explain` | Alert approval, `POST /api/demo/{scenario}` (M5) |
| Scenarios: `buea_tremor`, `prank_flood`, `station_down`, `truck_noise` | |

Scenario outcomes (speed 1):

| Scenario | Result |
|---|---|
| `buea_tremor` | `confirmed` 95/100 at 4.185 N 9.270 E (±5.6 km), Limbe prank `rejected`, 2 duplicates `merged`, alert `pending_approval` |
| `prank_flood` | `unverified_crowd` 9/100, 18 of 30 merged, conflict "3 people report ash; no instrument signal", no alert |
| `station_down` | BAK offline, zone ±5.6 → ±6.9 km, `confirmed` 92/100 (−3 instruments), issue "BAK offline for 4 min" |
| `truck_noise` | no event; the lone MAL trigger is logged as noise |

## Run locally (Windows PowerShell)

Run each command on its own line from the `sismo-api` folder. Use Python 3.11 (Render's version) if you have it. 3.13 also works locally. Avoid 3.15 because some wheels are not out yet.

```powershell
py -3.11 -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn backend.app.main:app --reload --port 8000
```

Open http://localhost:8000/docs for the interactive API.

In a second terminal (venv active), play the scenario:

```powershell
python simulator/simulate.py buea_tremor --speed 1 --reset
```

`--speed 10` plays the ~90 s scenario in ~9 s. `--reset` clears the database first.

Run the tests:

```powershell
python -m pytest -q
```

### Seismoscope CSV upload

Send the CSV as the raw request body. Columns: `scope_id,lat,lon,peak_displacement_mm,direction_deg,recorded_iso`.

```powershell
curl.exe -X POST http://localhost:8000/api/seismoscope/upload -H "Content-Type: text/csv" --data-binary "@records.csv"
```

## Environment

See `.env.example`. `FRONTEND_URL` takes a comma-separated list of allowed origins, for example `http://localhost:8080,https://sismo-web.onrender.com`.

## Deploy on Render (Web Service)

- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
- Environment: `FRONTEND_URL`, `AT_USERNAME`, `AT_API_KEY`, `ANALYST_TOKEN`, `PYTHON_VERSION=3.11.9`.
- Order: deploy the backend first. Put its URL in `sismo-web/js/config.js`, deploy the frontend, then set the backend's `FRONTEND_URL` to the frontend URL.
- Free web services sleep after 15 min idle and lose SQLite on restart. Open the site 2 minutes before the pitch and press Play to rebuild the data.

## Layout

```
backend/app/main.py        FastAPI app, CORS, routers
backend/app/config.py      settings + every fusion constant (ASSUMPTION - validate with geophysicist)
backend/app/db.py          SQLite engine, sessions, seeding
backend/app/models.py      SQLModel tables (PRD section 6)
backend/app/routers/       seismic, seismoscope, reports, events, demo, telco (M4)
backend/app/fusion/        fusion engine (M2)
backend/app/data/          stations, seismoscopes, quarters (approximate, verify)
backend/tests/             pytest
simulator/                 simulate.py + scenarios.py
```
