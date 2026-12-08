# Sismo — multi-source tremor verification for Mount Cameroon

Mount Cameroon (Fako, 4,040 m) is one of Africa's most active volcanoes, and hundreds of thousands of people live on its slopes in Buea, Limbe and Tiko. When the ground shakes, the information is scattered. A few seismic stations see it. Simple seismoscopes record it. Residents feel it and talk about it by phone and SMS, sometimes as rumours or pranks. **Sismo fuses these three sources by time and place.** It locates the tremor, filters out noise, pranks and duplicates, and shows one event with an **explainable confidence score from 0 to 100** on a live 3D map. An analyst approves any public alert; Sismo never sends one on its own.

This repo is the **backend** (FastAPI, fusion engine, simulator). The frontend is the separate [`sismo-web`](https://github.com/lepro11hazard-wq/sismo-web) repo.

## Live links

| What | Link |
|---|---|
| Landing page | https://sismo-web.onrender.com |
| Live dashboard | https://sismo-web.onrender.com/dashboard.html |
| Citizen report (3 taps, works offline) | https://sismo-web.onrender.com/report.html |
| API docs (Swagger) | https://sismo-api-rbqc.onrender.com/docs |
| USSD | `*384*18985#` on the [Africa's Talking sandbox simulator](https://developers.africastalking.com/simulator) |

> Free hosting sleeps after 15 minutes. Open https://sismo-api-rbqc.onrender.com/ about a minute before the demo to wake it.

## 60-second demo

1. **Wake the API:** open https://sismo-api-rbqc.onrender.com/ and wait for `"status":"ok"` (up to ~50 s on a cold start).
2. **Play:** open the [dashboard](https://sismo-web.onrender.com/dashboard.html) and press ▶. Story mode replays a simulated Buea tremor in 6 steps:
   1. A station picks up the vibration.
   2. The seismoscopes record displacement.
   3. Residents report, including a prank from Limbe.
   4. Fusion locates the event.
   5. The confidence score climbs **39 → 59 → 96**.
   6. The analyst is notified.
3. **Read the score:** open **Review** to see the score's parts, the gaps and conflicts (e.g. "SC-03 Limbe did not trigger") and the rejected prank.
4. **Approve:** press **Approve public alert**, then enter the analyst token and your name. The dashboard shows **"Alert approved by analyst"** with a **SANDBOX** line.
5. **SMS:** the approved alert arrives in the Africa's Talking sandbox simulator on the test numbers.
6. **Report as a resident:**
   - **USSD:** in the simulator, dial `*384*18985#` → `1` Report a tremor → strength → quarter.
   - **Web:** open [report.html](https://sismo-web.onrender.com/report.html) on a phone and tap Yes → strength → quarter.

   Each report appears live on the dashboard as a new column and in the report count.

## How the fusion works

Every new input (station pick, seismoscope record, citizen report) runs the engine:

1. **Normalize:** turn everything into intensity (MMI).
   - Citizen answers: Light / Strong / Very strong = III / V / VI.
   - Seismoscope displacement in millimetres.
   - Phone-sensor acceleration in g.
2. **Associate:** group inputs by time and place.
3. **Locate:** a grid search over station arrival times gives the epicenter, depth and an uncertainty zone.
4. **Intensity check:** compare each felt report and seismoscope with the shaking expected at its distance.
5. **Filters:**
   - **Duplicates:** the same phone (as its hash) or device within 10 min is merged into its first report.
   - **Rate limit:** more than 2 reports per phone per 10 min are merged.
   - **Pranks:** reports that are far too strong for their distance are rejected with a reason.
   - **Reporter trust:** starts at 0.5, rises when a report is confirmed and falls when one is rejected.
6. **Confidence (0–100):**

   | Part | Max | Meaning |
   |---|---|---|
   | Instruments | 40 | how many stations agree on the location, and how well |
   | Seismoscopes | 20 | share of nearby seismoscopes that recorded matching shaking |
   | Citizens | 30 | how many trusted, consistent people felt it |
   | Coherence | 10 | how well felt reports follow the expected fall-off with distance |

   States: candidate → probable (≥ 50) → confirmed (≥ 80, and the instruments must agree). A crowd with no instrument signal stays **unverified**.
7. **Explain:** the event carries:
   - its score breakdown;
   - a score history that says why each change happened (e.g. "+20 seismoscopes: 5 of 5 nearby agree");
   - a list of gaps and conflicts (a silent seismoscope, an offline station, reports timed before the event).

Every constant is in `backend/app/config.py`, marked `ASSUMPTION - validate with geophysicist`.

Scenarios (`POST /api/demo/{name}`, or the RUN buttons in the dashboard's Sensors tab):

| Scenario | Result |
|---|---|
| `buea_tremor` | confirmed 96/100, ±5.6 km, Limbe prank rejected, 2 duplicates merged, alert waits for approval |
| `prank_flood` | 30 SMS from 12 phones, no instruments: unverified 9/100, no alert |
| `station_down` | station BAK offline: wider zone (±7.6 km), still confirmed (93), issue "BAK offline" |
| `truck_noise` | one station triggers alone: no event |

## Safety and privacy

- **Human approval before any alert.**
  - `POST /api/events/{id}/approve` needs the `X-Analyst-Token` header to match `ANALYST_TOKEN`.
  - It records who approved and when. Approving twice sends nothing more.
  - Nothing is ever sent automatically.
- **Phone numbers are never stored.** USSD and web reports keep only the SHA-256 hash of the number. The alert's test numbers live in an environment variable and are not stored in the database or the logs.
- **Sandbox only.** The alert SMS goes to the Africa's Talking **sandbox** URL with username `sandbox`, so it cannot reach real phones. If the key or the numbers are missing, sending is skipped and logged.
- **Simulated data is labelled.** Every simulated value is marked `SIMULATED` in the API and the UI. Real reports from USSD and the web form are not.

## Honest limitations

- **Simulated sensors:** station picks, seismoscope records and the Story-mode reports are simulated. There is no live seismic feed yet.
- **Approximate positions:** station, seismoscope and quarter positions must be verified on site.
- **Placeholder constants:** every fusion constant is a placeholder to be validated by a geophysicist.
- **Free hosting:**
  - Render's free plan sleeps after 15 min, and the first request then takes about 50 s.
  - SQLite lives on a temporary disk, so a redeploy empties it. Press Play to rebuild the demo data.
- **SMS and USSD are sandbox only:** production needs a Cameroon short code and an operator agreement.
- **Not built yet:** inbound SMS (`POST /api/sms/inbound`), the phone-sensor page and the low-bandwidth page.

## Tech stack

- **Backend:** Python 3.11, FastAPI, SQLModel on SQLite, NumPy. WebSocket `/ws/live` for live updates.
- **Frontend** (`sismo-web`): plain HTML, CSS and JS, Three.js r160 for the 3D terrain (real elevation data), no build step.
- **Telco:** Africa's Talking sandbox (USSD callback `POST /api/ussd`, alert SMS after approval).
- **Hosting:** Render (Web Service + Static Site).
- **Tests:** pytest, run by GitHub Actions on every push.

## Run locally (Windows PowerShell)

From the `sismo-api` folder, one command per line:

```powershell
py -3.11 -m venv venv
```
```powershell
venv\Scripts\activate
```
```powershell
pip install -r requirements.txt
```
```powershell
copy .env.example .env
```
```powershell
uvicorn backend.app.main:app --reload --port 8000
```

Open http://localhost:8000/docs.

In a second terminal, in the `sismo-web` folder:

```powershell
python serve.py
```

Then open http://localhost:8080/dashboard.html and press ▶.

To run the tests (venv active):

```powershell
python -m pytest -q
```

To play a scenario from the command line instead of the dashboard:

```powershell
python simulator/simulate.py buea_tremor --speed 1 --reset
```

### Environment (`.env`, or Render environment variables)

| Variable | Use |
|---|---|
| `FRONTEND_URL` | allowed frontend origins, comma-separated, e.g. `https://sismo-web.onrender.com,http://localhost:8080` |
| `ANALYST_TOKEN` | required to approve an alert. If it's empty, approval is switched off (503). |
| `AT_USERNAME` | must be `sandbox` |
| `AT_API_KEY` | Africa's Talking sandbox API key |
| `AT_TEST_NUMBERS` | comma-separated sandbox test numbers that receive the approved alert |

Africa's Talking sandbox: set the USSD callback to `https://sismo-api-rbqc.onrender.com/api/ussd`.

## Deploy (Render)

- **sismo-api** (Web Service):
  - Build: `pip install -r requirements.txt`
  - Start: `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
  - Set `PYTHON_VERSION=3.11.9` and the variables above.
- **sismo-web** (Static Site): no build command, publish directory `.`. Its API address is set in `js/config.js`.

## Layout

```
backend/app/main.py         FastAPI app, CORS, routers, /ws/live
backend/app/ingest.py       store an input, broadcast it, run fusion, broadcast what changed
backend/app/fusion/         normalize, associate, locate, intensity, filters, confidence, explain
backend/app/routers/        seismic, seismoscope, reports, events (+ approve), telco (USSD), demo
backend/app/sms_gateway.py  sandbox alert SMS after approval
backend/app/demo_runner.py  Story mode and scenarios
backend/app/config.py       settings and every fusion constant
backend/tests/              pytest
simulator/                  scenarios
```

## Team

- _Name — role_ (to be filled in)
- _Name — role_
- _Name — role_
