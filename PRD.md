# Sismo PRD for Claude Code

Last updated: 7 Dec 2026

Build one milestone at a time. `CLAUDE.md` holds the working rules.

## 1. Product in one line

Sismo is a multi-source monitoring platform for Mount Cameroon. It ingests seismic station picks, seismoscope records and citizen reports (web, SMS, USSD, phone sensors), fuses them by time and place, locates events, filters noise and pranks, and shows each event with an **explainable confidence score** on a live map, with an Analyst view and a Responder view.

**Deadline:** submission Tuesday 8 Dec, 12:00. Pitch at 14:00. **Feature freeze at 10:00.**

## 2. Goals mapped to the judging criteria

| Criterion | Weight | What must work in the demo |
| --- | --- | --- |
| Data integration & accuracy | 30% | All 3 sources ingested → associated → located (grid search) → felt intensity checked → confidence breakdown + explanation |
| Usability & visualization | 25% | Live Leaflet map (stations, event zone, heatmap), Analyst + Responder modes, Story mode |
| Local context & resilience | 25% | SMS + USSD (Africa's Talking sandbox), offline-queued PWA reports, low-bandwidth page, station-down handling, EN/FR/Pidgin |
| Innovation & scalability | 20% | Phone-as-sensor page, reporter trust scores, explainable scores, human-approved alerts |

## 3. Non-goals (do NOT build)

- No machine-learning model, no blockchain, no native mobile app, no user accounts beyond one hard-coded analyst token.
- No real station data: all station feeds come from the simulator and are labelled **SIMULATED**.
- No automatic public alerts. A human always approves.

## 4. Tech stack

- **Backend:** Python 3.11 (3.13 OK locally), FastAPI, Uvicorn, WebSockets (built into FastAPI), SQLModel + SQLite, NumPy
- **Frontend:** plain HTML/CSS/JS (no build step), Leaflet 1.9, Leaflet.heat, Chart.js. Lives in its own repo (`sismo-web`). FastAPI does NOT serve it.
- **Offline:** service worker + IndexedDB queue
- **SMS/USSD:** Africa's Talking sandbox + simulator; `ngrok` for the public HTTPS callback (also required for the phone-sensor page)
- **Tests:** pytest for the fusion engine

## 5. Repos and folder structure

Two GitHub repos inside one local folder `C:\Users\Lepro\Documents\sismo\`. Claude Code runs from the parent `sismo/` folder.

```
sismo/
├── sismo-api/                    # repo 1 → Render Web Service
│   ├── CLAUDE.md
│   ├── PRD.md                    # this document
│   ├── README.md
│   ├── requirements.txt
│   ├── .python-version           # 3.11
│   ├── .env.example              # FRONTEND_URL, AT_USERNAME=sandbox, AT_API_KEY, ANALYST_TOKEN
│   ├── backend/
│   │   ├── app/
│   │   │   ├── main.py           # FastAPI app, routers, CORS, /ws/live
│   │   │   ├── config.py         # settings + ALL fusion constants
│   │   │   ├── db.py
│   │   │   ├── models.py         # SQLModel tables (section 6)
│   │   │   ├── realtime.py       # WebSocket manager + broadcast()
│   │   │   ├── routers/          # seismic, seismoscope, reports, telco, events, demo
│   │   │   ├── fusion/
│   │   │   │   ├── normalize.py  # UTC ms, WGS84, answers -> MMI, displacement -> MMI
│   │   │   │   ├── associate.py  # group picks/records/reports into events
│   │   │   │   ├── locate.py     # grid-search epicenter + uncertainty zone
│   │   │   │   ├── intensity.py  # predicted MMI vs distance, residuals
│   │   │   │   ├── filters.py    # rate limit, duplicates, outliers, trust
│   │   │   │   ├── confidence.py # 0-100 score + breakdown + state machine
│   │   │   │   ├── explain.py    # score history + evidence gaps/conflicts (8.8)
│   │   │   │   └── engine.py     # runs the pipeline on every new input
│   │   │   └── data/             # stations.json, seismoscopes.json, quarters.json
│   │   └── tests/
│   └── simulator/
│       ├── simulate.py           # python simulator/simulate.py buea_tremor --speed 1 --reset
│       └── scenarios.py          # section 9
└── sismo-web/                    # repo 2 → Render Static Site
    ├── index.html                # dashboard (Analyst / Responder / Story mode)
    ├── report.html               # citizen report PWA
    ├── sensor.html               # phone-as-sensor page
    ├── lowband.html              # text-only feed (< 50 KB)
    ├── manifest.json
    ├── sw.js
    ├── css/styles.css
    └── js/
        ├── config.js             # the ONLY place the API address lives
        ├── app.js                # WebSocket, state, mode toggle
        ├── map.js                # Leaflet layers
        ├── panels.js             # event card, breakdown, explain panel, timeline, report stream
        ├── story.js              # Story mode (section 9)
        ├── offline.js            # IndexedDB queue + sync
        └── sensor.js             # DeviceMotion + STA/LTA trigger
```

**js/config.js:**

```javascript
const IS_LOCAL = ["localhost", "127.0.0.1"].includes(location.hostname);
const API_BASE = IS_LOCAL ? "http://127.0.0.1:8000" : "https://sismo-api.onrender.com"; // replace after first deploy
const WS_BASE = API_BASE.replace(/^http/, "ws");
```

**Run locally:**
- Terminal 1 in `sismo-api`: `venv\Scripts\activate` then `uvicorn backend.app.main:app --reload --port 8000`
- Terminal 2 in `sismo-web`: `python -m http.server 8080`, open http://localhost:8080
- Simulator (venv active): `python simulator/simulate.py buea_tremor --speed 1 --reset`

**Deploy (Render):**
- `sismo-api`: Web Service. Build `pip install -r requirements.txt`. Start `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`. Env vars: `FRONTEND_URL`, `AT_USERNAME`, `AT_API_KEY`, `ANALYST_TOKEN`, `PYTHON_VERSION=3.11.9`.
- `sismo-web`: Static Site. No build command. Publish directory `.`.
- Order: backend first → put its URL in `config.js` → deploy frontend → set backend `FRONTEND_URL` to the frontend URL.
- Free web services sleep after 15 min idle and lose SQLite on restart: open the site 2 minutes before the pitch and press Play to rebuild the data.

## 6. Data model (SQLModel tables)

All rows carry `simulated` (bool). All timestamps are **UTC milliseconds**. All coordinates are **WGS84 decimal degrees**.

- **Station**: code (PK), name, lat, lon, elevation_m, kind (`digital`), status (`online`/`offline`), last_heartbeat_ms, simulated
- **SeismicPick**: id, station_code, phase (`P`/`S`), arrival_ms, amplitude, frequency_hz, received_ms, simulated
- **SeismoscopeRecord**: id, scope_id, lat, lon, peak_displacement_mm, direction_deg, recorded_ms, received_ms, simulated
- **Report**: id, source (`web`/`sms`/`ussd`/`phone_sensor`), phone_hash (SHA-256, never raw numbers), device_id, lat, lon, quarter, device_ms, received_ms, mmi (1-12), answers (JSON), sounds (bool), visible_signs (JSON: gas, ash, rockfall, glow), raw_text, language, status (`pending`/`accepted`/`flagged`/`rejected`/`merged`), reason, weight (0-1), event_id, simulated
- **Reporter**: phone_hash (PK), trust (0-1, starts 0.5), n_confirmed, n_rejected
- **Event**: id, origin_ms, lat, lon, depth_km, magnitude_est, uncertainty_km, zone_geojson, confidence (0-100), breakdown (JSON), **score_history (JSON)**, **evidence_issues (JSON)**, state, n_stations, n_scopes, n_reports, alert_status (`none`/`pending_approval`/`approved`), created_ms, updated_ms, simulated

## 7. API

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/seismic/picks` | Batch of picks `[{station_code, phase, arrival_ms, amplitude, frequency_hz}]` |
| POST | `/api/seismic/heartbeat` | `{station_code, ts_ms}` |
| POST | `/api/seismoscope` | One record (JSON) |
| POST | `/api/seismoscope/upload` | CSV body (`text/csv`): `scope_id,lat,lon,peak_displacement_mm,direction_deg,recorded_iso` |
| POST | `/api/reports` | Web/PWA report (keeps `device_ms` for offline-synced reports) |
| POST | `/api/sensor/trigger` | Phone sensor: `{device_id, lat, lon, peak_g, ts_ms}` |
| POST | `/api/sms/inbound` | Africa's Talking form-encoded SMS. Syntax: `Q <1-5> <QUARTER> [RUMBLE] [ASH\|GAS\|ROCK\|GLOW]` |
| POST | `/api/ussd` | Africa's Talking USSD callback, `CON`/`END` menu in EN/FR/Pidgin |
| GET | `/api/events`, `/api/events/{id}` | Events with breakdown and linked inputs |
| GET | `/api/events/{id}/explain` | Score, breakdown, score_history, evidence_issues |
| GET | `/api/stations`, `/api/seismoscopes`, `/api/quarters`, `/api/reports?since=` | Reference + feeds |
| POST | `/api/events/{id}/approve` | Analyst approves alert (needs `ANALYST_TOKEN`), sends sandbox SMS to quarter heads |
| POST | `/api/demo/{scenario}` | Starts a simulator scenario; `/api/demo/reset` clears the DB |
| GET | `/lowband` | Server-rendered text-only feed |
| WS | `/ws/live` | Messages: `event_upsert`, `report`, `station_status`, `pick`, `scope`, `story_step`, `analyst_notification` |

## 8. Fusion engine spec (the core: build and test first)

All constants live in `config.py`, each marked `ASSUMPTION - validate with geophysicist`.

**8.1 Normalize**
- Citizen answers → MMI using plain questions: felt it? (II-III) · hanging objects swung? (IV) · woke you / objects fell? (V) · hard to stand? (VI) · damage? (VII+). SMS level 1-5 maps to MMI II, III, IV, V, VI.
- Seismoscope peak displacement → approximate MMI with a lookup table in config (placeholder values).
- Quarter name → lat/lon from `quarters.json` when GPS is missing.

**8.2 Associate**
- Open a candidate when **≥ 3 stations** have P picks within **10 s** of each other.
- Attach seismoscope records and reports between **origin − 60 s and origin + 20 min** and within **40 km** of the epicenter.
- Crowd-only cluster (≥ 8 reports within 5 min and 5 km, no picks) → event in state `unverified_crowd`.

**8.3 Locate (grid search)**
- Grid: lat 4.00-4.35, lon 8.95-9.45, step 0.005°; depth 0-30 km, step 2 km.
- Constant P velocity **6.0 km/s** (assumption). Per cell: travel time to each station, origin time = mean(observed − travel), RMS residual.
- Best cell = epicenter. Uncertainty zone = cells with RMS ≤ best + 0.15 s → convex hull GeoJSON; uncertainty_km = max distance from epicenter.
- Ignore offline stations. With fewer than 3 stations: intensity-weighted centroid of seismoscopes and accepted reports, uncertainty ≥ 8 km.
- Magnitude: rough estimate from amplitude and distance, labelled "approximate".

**8.4 Felt-intensity check**
- Predicted MMI decreases with hypocentral distance (simple attenuation formula, placeholder coefficients in config).
- Report residual = observed − predicted. ≤ 1.5 → consistent; > 2.5 → outlier.

**8.5 Filters**
- Rate limit: 2 reports per phone_hash per 10 min; extras → `merged`.
- Duplicate: same phone_hash or device_id within 10 min → `merged` into the first.
- Timing: device time before origin − 60 s → `flagged`.
- Spatial outlier (residual > 2.5) → `rejected` with a reason string shown in the UI.
- Report weight = reporter.trust × consistency. Trust +0.05 when a report matches a confirmed event, −0.15 when rejected (clamped 0.05-1).
- Visible signs (ash, gas, glow, rockfall) from ≥ 3 independent reporters always go to the analyst, even with no instruments.
- Single-station trigger with no others within 10 s → logged as noise, no event.

**8.6 Confidence (0-100, always with breakdown)**
- Instruments **/40**: 0 if < 3 stations; else 25 + 3 per extra station (max 35), − penalty for RMS above 0.3 s, + 5 if RMS < 0.2 s.
- Seismoscopes **/20**: share of scopes within 25 km that triggered with a consistent MMI.
- Citizens **/30**: min(1, sum of weights / 20) × share of consistent reports × 30.
- Coherence **/10**: how well report MMIs fit the attenuation curve.
- States: ≥ 80 → `confirmed` (needs instruments ≥ 20); 50-79 → `probable`; < 50 → `candidate`; crowd only → `unverified_crowd`; instruments only with 0 reports in a populated zone → `instrument_only`.
- Confirmed + population exposed → `alert_status = pending_approval` + broadcast `analyst_notification`. Never auto-send.

**8.7 Station health:** no heartbeat for 120 s → `offline`, broadcast `station_status`, re-run location without it.

**8.8 Explainability: why the score moved, and what is missing**

`fusion/explain.py` records why the score moves and what evidence is missing or conflicting.

*Score history.* Each re-score appends to `Event.score_history`: `{ms, score, delta, component, reason}`. One entry per cause, in plain English, for example:
- `+25 instruments` — "3 stations agree on the location (RMS 0.18 s)"
- `+8 seismoscopes` — "SC-01 Bokwango displacement matches the predicted intensity"
- `+14 citizens` — "21 consistent reports from 4 quarters"
- `−4 instruments` — "Station BAK went offline; location uncertainty grew to 6 km"
- `−2 citizens` — "Report from Limbe (MMI VI) rejected: 3 levels above the predicted intensity"

*Evidence gaps and conflicts.* `Event.evidence_issues` = list of `{kind, severity, text, refs}`, recomputed on every update:

| Kind | Rule | Example text |
| --- | --- | --- |
| missing | No seismoscope within 25 km triggered | "No seismoscope confirmation near the epicenter" |
| missing | Fewer than 3 stations online | "Location from 2 stations only, low accuracy" |
| missing | A populated quarter within 10 km sent 0 reports after 5 min | "No reports yet from Great Soppo" |
| missing | Station offline | "BAK offline for 47 min" |
| conflict | Crowd median MMI ≥ 2 levels above predicted | "People report stronger shaking than instruments suggest" |
| conflict | Seismoscope MMI disagrees with predicted by ≥ 2 | "SC-03 Limbe reading inconsistent with location" |
| conflict | Visible signs without instrument support | "3 people report ash; no instrument signal" |
| conflict | Report device time before origin − 60 s | "2 reports timed before the event started" |

Severity `high` lowers the state one level (confirmed → probable) until resolved; `low` is shown only.

*UI.* The event card gets a **"Why this score"** panel (timeline of +/− changes with reasons) and a **"Gaps & conflicts"** list with severity badges, both live over the WebSocket. Responder mode shows the top issue in one plain sentence.

## 9. Reference data, simulator and Story mode

**Mount Cameroon summit:** 4.2167 N, 9.1725 E. **Buea centre:** about 4.167 N, 9.233 E. Map centre 4.17 N, 9.20 E, zoom 10.

**Stations** (codes from IRGM's network; **positions approximate and simulated**):

| Code | Lat | Lon |
| --- | --- | --- |
| EKT | 4.214 | 9.325 |
| ESU | 4.249 | 9.106 |
| IDE | 4.236 | 8.995 |
| BOJ | 4.049 | 9.219 |
| MAL | 4.129 | 9.388 |
| BAK | 4.129 | 9.069 |

**Quarters gazetteer:** Molyko, Bokwango, Great Soppo, Bonduma, Mile 16, Muea, Bota, Down Beach, Limbe, Mile 4, Mutengene, Tiko, Ekona, Idenau, Bakingili. Coordinates approximate, file marked "approximate, verify".

**Scenarios (`simulator/scenarios.py`):**
1. `buea_tremor`: hypocenter 4.18 N, 9.27 E, depth 8 km, M~3.4. Picks for all online stations with ±0.1 s noise; 3 seismoscope records; 45 reports over Buea quarters with MMI from the attenuation formula ± 1; 1 prank ("Q 5 LIMBE"); 2 duplicates; 3 offline-synced late reports. ~90 s at speed 1.
2. `prank_flood`: 30 reports, no instruments → `unverified_crowd`, no alert.
3. `station_down`: BAK stops sending heartbeats → offline, zone widens.
4. `truck_noise`: one station triggers alone → logged as noise, no event.

**Story mode (the judges' demo).** A "Play event" button runs `buea_tremor` as six visible steps. Each step appears in a **Live story** panel with a timestamp and a map highlight, and pauses about 8 seconds (a "Step" button advances manually). The backend broadcasts `story_step` messages:

1. **Station detects vibration:** EKT pulses, its waveform appears with the P pick, the other stations follow.
2. **Seismoscope records displacement:** SC-01 (Bokwango) shows peak displacement and a direction arrow.
3. **Residents report:** SMS, USSD and web reports drop onto the map one by one; the prank arrives.
4. **Fusion correlates:** the event zone polygon draws itself; linked inputs are outlined.
5. **Confidence changes:** the ring animates candidate → probable → confirmed (e.g. 35 → 72 → 91), breakdown bars fill, "Why this score" fills in.
6. **Analyst notified:** a notification card slides in ("Confirmed event · 91 · 4.4 km NE of Buea · Review") with a sound and a browser notification; clicking it opens the event and the "Approve alert" button.

## 10. Frontend spec

**Look:** background `#0B0A09`, lava `#FF5A1F`, ember `#FFB020`, stations `#38BDF8`, text `#F2EDE6`; fonts Space Grotesk (headings), Inter (body), JetBrains Mono (numbers); glass cards; dark map tiles (CARTO Dark Matter).

**index.html (dashboard)**
- Live map: stations (green/red by health), seismoscopes, event zone polygon, epicenter pulse, report heatmap (Leaflet.heat), report dots coloured by status.
- Event card: state badge, confidence ring, 4 breakdown bars, epicenter, depth, magnitude (approx.), "Why this score", "Gaps & conflicts", timeline.
- Report stream with Accepted / Rejected / Merged badges and the reason.
- Station health list. Live story panel + Play / Step buttons. Demo buttons (Analyst mode): run each scenario, reset.
- **Responder mode:** what / where / how sure / what to do, affected quarters by MMI, top issue sentence, "Approve alert & notify quarter heads".
- Footer chips: SMS gateway status, offline-queue count, low-band link, language.

**report.html (PWA):** quarter picker (GPS optional), the 5 plain questions, sounds, visible signs, EN/FR/Pidgin switch. Offline: saves to IndexedDB with `device_ms`, syncs on reconnect, shows "3 reports waiting to send".

**sensor.html:** "Start sensor" button (iOS needs `DeviceMotionEvent.requestPermission()` from a tap, and HTTPS). STA/LTA on acceleration magnitude; POST `/api/sensor/trigger` when the ratio passes a threshold. Phone lies flat.

**lowband.html:** plain text list of latest events and reports, no JS, < 50 KB.

## 11. Milestones

| # | By | Milestone | Done when |
| --- | --- | --- | --- |
| M1 | 18:00 Mon | Scaffold, models, reference data, simulator | ✅ Done (sismo-api 7e10d75, sismo-web 1ee6602) |
| M2 | 23:00 Mon | Fusion engine + explainability + tests + 3 more scenarios | pytest green; scenario outcomes in section 12 |
| M3 | 03:00 Tue | Dashboard live via WebSocket + Story mode + analyst notification | Map, event card, explain panel, report stream update live; Story mode plays 6 steps |
| M4 | 07:00 Tue | SMS/USSD, PWA offline queue, sensor page, low-band | Each works in the demo |
| M5 | 10:00 Tue | Responder mode, alert approval, polish, README, deploy, **feature freeze** | Full demo runs 3 times without errors |
| — | 10:00-12:00 | Record backup demo video, submit | Submitted |

Sleep in shifts between 03:00 and 07:00.

## 12. Acceptance checklist

- [ ] `buea_tremor` ends `confirmed` near 4.18 N 9.27 E with breakdown; Limbe prank `rejected` with reason; duplicates `merged`
- [ ] `prank_flood` ends `unverified_crowd`, no alert
- [ ] `station_down`: BAK goes offline, zone widens, confidence drops a little, a "missing" issue appears
- [ ] `truck_noise` creates no event
- [ ] Judge sends an SMS prank → shows as Rejected with a reason
- [ ] Phone in airplane mode submits a report → syncs later with the correct time
- [ ] Tap the table → phone-sensor triggers appear
- [ ] Story mode plays all six steps; analyst notification appears at step 6
- [ ] "Why this score" shows each +/− change with its reason; "Gaps & conflicts" shows at least one missing and one conflicting item
- [ ] Responder mode → approve alert → sandbox SMS sent
- [ ] `/lowband` loads on a slow connection

## 13. Next prompt for Claude Code (M2)

```
Build Milestone M2 from PRD section 8, test-first, one file at a time:
normalize.py, locate.py, intensity.py, filters.py, confidence.py, explain.py, associate.py, engine.py.
- Each fusion step has a plain-English docstring and pytest tests.
- engine.py runs on every new input and updates Event + Report statuses + Reporter trust.
- Add score_history and evidence_issues to Event, and GET /api/events/{id}/explain.
- Write the other 3 scenarios: prank_flood, station_down, truck_noise.
Done when pytest is green and the first four items of section 12 pass.
Show me the final event JSON for each scenario.
```
