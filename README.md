# sismo-api

Backend and simulator for **Sismo**, a multi-source monitoring platform for Mount Cameroon.
It takes in seismic station picks, seismoscope records and citizen reports, and fuses them into located events with an explainable confidence score.

The frontend lives in the separate `sismo-web` repo. This API does **not** serve it. It allows the frontend's origin through CORS (`FRONTEND_URL`).

> All station feeds, seismoscope records and simulator reports are **SIMULATED**. Each row carries `simulated: true`.

## Status: milestone M3

| Works | Not yet |
|---|---|
| All ingest endpoints (picks, heartbeat, seismoscope JSON + CSV, reports, sensor trigger) | SMS / USSD endpoints, `/lowband` (M4) |
| Fusion engine runs on every input: normalize, associate, locate, intensity check, filters, confidence, explain, trust | Alert approval `POST /api/events/{id}/approve`, quarter-head SMS (M5) |
| `GET /api/events`, `/api/events/{id}` (with linked inputs), `/api/events/{id}/explain`, `/api/stations`, `/api/reports`, `/api/seismoscopes/records?event_id=` | |
| WebSocket `/ws/live`: `event_upsert`, `report`, `station_status`, `pick`, `scope`, `story_step`, `analyst_notification`, `reset` | |
| Story mode: `POST /api/demo/play` (6 steps, ~8 s each), `POST /api/demo/step`, `POST /api/demo/reset`, `GET /api/demo/state` | |
| `POST /api/demo/{scenario}` plays a scenario inside the API | |

Story mode plays `buea_tremor` as six steps. Fusion is paused while the raw inputs arrive, so the audience sees them first:

1. Station detects vibration: heartbeats, then picks, with EKT first.
2. Seismoscope records displacement: SC-01 Bokwango first. SC-03 Limbe stays silent.
3. Residents report: web, SMS and USSD reports, including the Limbe prank and 2 phones with a wrong clock.
4. Fusion correlates: picks only. The event zone appears (candidate 39).
5. Confidence changes: seismoscopes are added (probable 59), then reports (confirmed 95).
6. Analyst notified: an `analyst_notification` is sent. No alert is ever sent automatically.

"Why this score" lines are net summaries, e.g. "5 of 5 nearby seismoscopes agree (Bokwango, Molyko, Ekona, Muea, Tiko)" and "45 consistent reports from 6 quarters · 1 prank rejected · 2 duplicates merged". Simulated picks carry Gaussian timing noise (σ 0.1 s), so the location RMS is about 0.07 s, not a perfect fit.

Gaps & conflicts at the end: "SC-03 Limbe did not trigger (expected MMI III)" and "2 reports timed before the event started".

Scenario outcomes (speed 1):

| Scenario | Result |
|---|---|
| `buea_tremor` | `confirmed` 96/100 at 4.185 N 9.265 E (±5.6 km), Limbe prank `rejected`, 2 duplicates `merged`, alert `pending_approval` |
| `prank_flood` | `unverified_crowd` 9/100, 18 of 30 merged, conflict "3 people report ash; no instrument signal", no alert |
| `station_down` | BAK offline, zone ±5.6 → ±7.6 km, `confirmed` 93/100 (−3 instruments), issue "BAK offline for 4 min" |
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

Or drive the dashboard: start `sismo-web` (`python serve.py` in that folder), open http://localhost:8080 and click **Play the live event**, or open http://localhost:8080/dashboard.html and press **Play event**.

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

## Deploy on Render

Deploy the API first, because the frontend needs its URL. Checked: `requirements.txt` installs on Python 3.11.9, all tests pass there, and the start command below serves the API with CORS limited to `FRONTEND_URL`.

### 1. sismo-api as a Web Service

1. Render dashboard: **New + > Web Service**, then connect the `sismo-api` GitHub repo.
2. Fill in:
   - Language: **Python 3**
   - Branch: `main`
   - Root Directory: leave empty
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
   - Instance Type: **Free**
3. **Environment Variables**:
   - `PYTHON_VERSION` = `3.11.9` (`.python-version` says the same; this makes it explicit)
   - `FRONTEND_URL` = `http://localhost:8080` for now. You change it in step 3.
   - `ANALYST_TOKEN`, `AT_USERNAME`, `AT_API_KEY` can stay empty until M4/M5.
4. **Advanced > Health Check Path**: `/`
5. Click **Deploy Web Service**. When the log shows `Uvicorn running`, copy the URL at the top of the page (for example `https://sismo-api-ab12.onrender.com`).
6. Check it: open `<that URL>/` (you should get `"status":"ok"`) and `<that URL>/docs`.

### 2. sismo-web as a Static Site

1. In the `sismo-web` repo, open `js/config.js` and replace `PROD_API_BASE` with the URL from step 1.5 (https, no trailing slash). Commit and push.
2. Render: **New + > Static Site**, then connect the `sismo-web` repo.
   - Branch: `main`
   - Root Directory: leave empty
   - Build Command: leave empty (if Render insists, use `echo static`)
   - Publish Directory: `.`
3. Click **Deploy Static Site** and copy its URL (for example `https://sismo-web-cd34.onrender.com`).

### 3. Allow the frontend in CORS

1. Back in the sismo-api service: **Environment**, set `FRONTEND_URL` to the static site URL with no trailing slash.
   To keep local development working against the deployed API too, use a comma-separated list: `https://sismo-web-cd34.onrender.com,http://localhost:8080`.
2. **Save, rebuild, and deploy**.
3. Open the static site and click **Play the live event** (or open `/dashboard.html`, wait for the `live` chip, and press **Play event**).

### Notes

- Free web services sleep after 15 min idle. The first request takes about 50 s to wake the service.
- SQLite lives on the service's temporary disk, so a restart or redeploy empties it. Stations are reseeded on start. Open the site 2 minutes before the pitch and press Play to rebuild the data.
- Each push to `main` redeploys both services (Auto-Deploy is on by default).
- After changing frontend files, bump `?v=` in `dashboard.html` so browsers fetch the new files.

## Layout

```
backend/app/main.py        FastAPI app, CORS, routers, /ws/live, sweeper
backend/app/ingest.py      store an input, broadcast it, run fusion, broadcast changes
backend/app/realtime.py    WebSocket hub (one ordered queue)
backend/app/demo_runner.py Story mode and in-process scenarios
backend/app/serialize.py   JSON shapes for REST and /ws/live (SIMULATED label)
backend/app/config.py      settings + every fusion constant (ASSUMPTION - validate with geophysicist)
backend/app/db.py          SQLite engine, sessions, seeding
backend/app/models.py      SQLModel tables (PRD section 6)
backend/app/routers/       seismic, seismoscope, reports, events, demo, telco (M4)
backend/app/fusion/        fusion engine (M2)
backend/app/data/          stations, seismoscopes, quarters (approximate, verify)
backend/tests/             pytest
simulator/                 simulate.py + scenarios.py
```
