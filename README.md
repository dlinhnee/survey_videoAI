# Survey Video AI — V4.0 HTML + FastAPI

Standalone migration from the uploaded V3.1.2 source. No Streamlit dependency and no modification of the previous Git branch or databases. Native HTML/CSS/JavaScript for both survey and dashboard, Python API for persistence/allocation, SQLite **only for local demo**, existing TiDB Cloud for shared pilot and official data.

## 1. Start locally (Mac)
Download and unzip the archive into Downloads. In a **new Terminal**, run:
```bash
cd ~/Downloads/survey_html_v40
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run_local.py
```
Open http://localhost:8506/ (survey), http://localhost:8506/admin (dashboard). The terminal prints a random local demo admin password if none was configured. Username: `admin`. The SQLite demo data stays in `data/demo.sqlite3`; this does **not** connect to TiDB or count toward official data. Stop with Ctrl+C. Use `python run_local.py --port 8507` if port 8506 is occupied. To test different participants, use separate browser profiles or private windows after closing all prior private windows. Normal reload resumes the same participant. The local demo password changes on restart unless you set `ADMIN_PASSWORD` or configure a password.

## 2. Existing TiDB database (when local demo works)
1. Use MySQL Workbench -> Survey_Cloud (the existing TiDB connection, not localhost). Open and execute all of **database_v40.sql** once. It creates only 3 new v40_* tables. It does not update/delete V3.0/V3.1 tables. Check there are demo/pilot/official rows, each 75 per cell. Back up important live data before database work.
2. Reuse local Streamlit credentials without exposing them:
```bash
cd ~/Downloads/survey_html_v40
source .venv/bin/activate
python configure_tidb.py ~/Downloads/ai_survey_streamlit/.streamlit/secrets.toml
python check_connection.py
python run_local.py
```
If old secrets are split among files or not saved locally, copy `settings.example.toml` to `settings.local.toml` and fill in actual values from your private dashboard; don't share or commit that file. `configure_tidb.py` never prints passwords or changes existing files/database. The dashboard now uses the existing admin password and **new** TiDB tables. Existing V3.1 data remains available in the old dashboard; don't merge it automatically.

## 3. Research design
- One participant sees exactly **one** of six video conditions. Three categories: NORD (tumbler), LX (speaker), Nét Việt (tote). A = AI disclosure, B = no disclosure. Server allocates randomly in balanced blocks of 6 or 12 when all cells have capacity; if some cells are full, allocates among available cells. Reservations last 30 minutes; late submissions retain assignment and become additional if the primary quota is full. For each phase, default goal is 450 completed primary responses (6 × 75). Quota counts completions, not automatically validated samples; flags require manual review and may reduce final usable N.
- Consent, age/recent-viewing screening and 39 question items based on V3.1.2; retains GS, ATT2, BA, ADS, MC1/MC2, demographics and AI scales; no ATT1/F4. BA now asks about the brand **without restating its name** (avoids giving away BR1). BR1: free text immediately before MC1; records raw answer and preliminary correctness in export. Flag is a prompt for review, not automatic exclusion. Recognizes case, accents, whitespace and LX A84. Confirm near matches manually.
- No back to ads or previous answered questions; replay possible before moving on from video. Browser video played ranges + end event verify at least 95% playback; not proof of attention. Participant token in HTTP-only cookie persists 30 days, stage and answers are server-side. No names, phone numbers, user-supplied identifying info requested. Same browser resumes; different device/private window may start separate participant; use your research screening rules. Withdrawal deletes only that current participant. 
- Dashboard: phase isolation, 6-cell quota, A/B totals, flags by participant, raw CSV and Excel (Responses, Demographics, Quality Flags, Codebook, Summary). Exports include product, brand, assigned condition, DISCLOSE, revision, watch time, coverage, quality flags and BR1. Keep demo/pilot/official and revisions separate during analysis.
- Pilot and official freeze the instrument revision on first consent. Demo can be revised. Do not change the approved pilot or official instrument in place. For a fresh pilot after instrument changes, preserve old pilot exports and plan a new isolated revision before inviting respondents.
- Official mode is intentionally blocked: set actual contact in `questionnaire.json` and `official_ready: true` only after approving stimuli/instrument and pilot. Set `survey_phase = "official"` in private config or SURVEY_PHASE environment. Phase is server-controlled; URL parameters cannot switch it.
- Default target is 75 each; change only before starting a phase, with a new agreed quota. For TiDB, edit `v40_quota.target_per_cell` in SQL (e.g. 80 = 480 total) before consent. SQLite's TARGET_PER_CELL applies on initial database creation only. Don't delete real data to adjust target.

## 4. Replace video later
The 6 supplied working videos are included under hash filenames in assets/. To update a pair, first ensure both are exactly about 10 seconds, identical except consistent disclosure wording/placement, same audio and brand. Example:
```bash
python replace_videos.py nord --a ~/Downloads/nord_label.mp4 --b ~/Downloads/nord_no_label.mp4
```
Supported products: `nord`, `lx`, `netviet`. Restart server to use the new config. The script copies files to assets/, updates the manifest, preserves old files, and disables official approval. It computes SHA-256 but does not verify visual content, labels/audio, or duration. No code changes necessary. Avoid mixing stimulus revisions in pilot/official. For final experiment, check consistency of label spelling, size, contrast, timing across all products and verify the brand names. The current videos are provisional per the researcher.

## 5. Later deploy (not done yet)
FastAPI needs a Python web host, not GitHub Pages or Streamlit Community Cloud. Keep GitHub branch streamlit-v3 untouched. Use a new repo or branch for V4; avoid adding credentials or data. Start command on a Python host:
```bash
uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}
```
Set environment variables DB_MODE=tidb, DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME=ai_survey_streamlit_db, ADMIN_PASSWORD (16+ chars), SURVEY_PHASE=demo/pilot/official, SECURE_COOKIE=true when HTTPS serves the public link. Database credentials never go into HTML/JS. TLS certificate/hostname verification is enabled. All admin routes require Basic Auth; use HTTPS, strong unique password and host-level rate limiting / access restriction when possible. Do not publish the survey at official phase until completing a real cloud test and pilot. 450 participants collected over time differ from 450 simultaneous users. Test real load on your chosen host/database; this build does not guarantee hosting capacity or availability. Video files are served via authenticated-by-session Range requests; if bandwidth is limited, consider hosting infrastructure with private media URLs/CDN after validating design. No public video filenames are returned; no A/B condition or correct BR1 answer is exposed via the survey API.

## 6. Tests
```bash
python -m pip install httpx
python -m unittest discover -s tests -v
```
Tests use temporary SQLite, not TiDB. Test the cloud database and both mobile/desktop browsers before collecting real data.
