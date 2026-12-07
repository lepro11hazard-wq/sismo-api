# Sismo — rules for Claude Code

## Project layout (two repos, one parent folder)
- `sismo/sismo-api/` — FastAPI backend + simulator + PRD.md + this file. Deployed as a Render Web Service.
- `sismo/sismo-web/` — plain HTML/CSS/JS frontend. Deployed as a Render Static Site.
- Claude Code is started from the parent `sismo/` folder so it can work in both repos.

## Rules
- Read `sismo-api/PRD.md` before any work. Build ONLY the current milestone.
- Backend: Python 3.11, FastAPI, SQLModel/SQLite, NumPy. Frontend: plain HTML/CSS/JS, Leaflet, Leaflet.heat, Chart.js. No build tools, no React.
- FastAPI does NOT serve the frontend. Add CORSMiddleware allowing the `FRONTEND_URL` env var.
- The frontend never hard-codes the API address: everything goes through `sismo-web/js/config.js` (API_BASE / WS_BASE).
- All fusion constants go in `backend/app/config.py` with a comment "ASSUMPTION - validate with geophysicist".
- Timestamps: UTC milliseconds everywhere. Coordinates: WGS84 decimal degrees.
- Never store raw phone numbers: SHA-256 hash them.
- Never send a public alert automatically. Alerts need POST /api/events/{id}/approve.
- Every simulated value is labelled SIMULATED in the API and the UI.
- Write pytest tests for every function in `backend/app/fusion/`.
- Keep functions small. Explain each fusion step in a docstring in plain English.
- The developer uses Windows PowerShell: give commands one per line (no `&&`), activate venv with `venv\Scripts\activate`.
- After each milestone: run tests, run the simulator, list what works and what is left.
- Ask before adding any library not listed in the PRD.

## Run locally
- Terminal 1 (in sismo-api): `uvicorn backend.app.main:app --reload --port 8000`
- Terminal 2 (in sismo-web): `python serve.py` then open http://localhost:8080 (landing) or http://localhost:8080/dashboard.html
  (`serve.py` = `http.server` + Range requests, needed to scrub the landing-page video)

## Deploy (Render)
- sismo-api: Web Service, build `pip install -r requirements.txt`, start `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
- sismo-web: Static Site, no build command, publish directory `.`
