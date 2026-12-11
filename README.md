# Web-based Experimental Survey Platform

Prototype for an AI disclosure A/B experiment. Vietnamese responsive interface, Python FastAPI backend, MySQL storage. The included 10-second video and six Likert items are placeholders, not a validated study instrument.

## Run on macOS (Python 3.10+; Python 3.13 is suitable)

Open Terminal in the extracted project folder (the folder containing `app.py`):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
nano .env
# Set your MySQL password; run database.sql in MySQL Workbench first.
python app.py
```

Open http://localhost:8000. To stop, press Control+C.

Windows PowerShell: use `py -m venv .venv` and `.venv\Scripts\Activate.ps1` instead of the first two commands. The remaining commands are the same.

## Test on a phone

The server listens on all network interfaces. Connect the phone and computer to the same Wi-Fi. On Mac find the computer's IP in System Settings > Wi-Fi > Details > TCP/IP, or try `ipconfig getifaddr en0`. Open `http://YOUR-MAC-IP:8000` on the phone. Local firewall/network isolation can prevent access. No Python installation is needed on the phone. This is not a public Internet link.

## Customize

- Replace `static/advertisement.mp4` with your final MP4 (H.264 video, AAC audio recommended). Both groups use the same file. A sees a disclosure overlay; B sees no overlay. Edit the label text in `static/survey.js` and appearance in `static/style.css`. Fullscreen is discouraged; verify label exposure on actual devices before collecting data.
- Change `QUESTIONS` in `app.py`. AS and BA items are illustrative only. Replace with appropriately adapted and validated scales, and review the response anchors. AI disclosure is a randomized binary condition, not a Likert scale in this prototype.
- Edit consent, research contact, data retention, eligibility, and debrief text in `static/survey.js`. Obtain appropriate ethics/supervisor approval; the 18+ condition is a prototype assumption. Do not use the pilot disclaimer for a real study after replacing it with approved content.
- The assignment is independent random 50/50, not forced equal group sizes. A session cookie keeps the assignment stable on refresh. Clearing cookies or another browser/device can generate a new response. No invasive fingerprinting or guaranteed duplicate detection.
- Completion requires the video to reach the end and the browser to report at least 95% of unique video duration played. This is not server-verified attention or a true viewing-time measure; replay and elapsed time differ. No tab/face tracking. Record exclusions and missing-data rules before collecting data.
- The question order is fixed. The manipulation check comes after the outcome items. It does not automatically exclude anyone.
- A participant may withdraw while the session cookie is available. A new withdrawal process/contact is needed if the cookie is unavailable. Server/hosting logs can still record IP addresses separately; review provider settings and disclose as appropriate.

## Export data

```bash
python app.py export
```

Open `data/survey_responses.csv` in Excel or R. This includes incomplete sessions; filter `completed == 1` as appropriate. `ai_disclosure`: A=1, B=0. `watch_seconds` is the unique playback duration reported by the browser, not wall-clock time. All timestamps are UTC. CSV does not include session tokens.

For an online administrator export, set a strong `ADMIN_PASSWORD` environment variable on the server and access `/admin/export` over HTTPS (username `admin`). The route is disabled if the variable is absent. Never commit passwords, CSV or database files to GitHub.

## GitHub / hosting

This is a Python web application, not a GitHub Pages static website. Push the code (prefer a private repository), then deploy to a Python-compatible hosting service. Example build command: `pip install -r requirements.txt`. Start command: `uvicorn app:app --host 0.0.0.0 --port $PORT` (on a platform providing PORT). Configure HTTPS and set `SECURE_COOKIE=1`. Set DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME to your persistent MySQL instance and initialize database.sql. Use a restricted database account and secure database connectivity for production. Back up the database and verify restart persistence. Do not use ephemeral storage for real research responses. Provider configuration and cost are not included/tested.

Before launch: replace demo content, review ethics and privacy, test phone playback and label exposure (iOS/Android), test both groups, review exported data, verify persistent storage and HTTPS, run a pilot. The prototype has not been penetration-tested and does not prevent automated submissions. Add rate limiting and production access controls before public collection.
