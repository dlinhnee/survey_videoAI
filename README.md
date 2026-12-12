# V3.0 — Streamlit Experimental Survey (demo)

This is a new Streamlit implementation based on the uploaded V2.5 questions, demographic codes, demo video, and Excel export. The original Railway `main` branch and `ai_survey_db` must stay untouched. No real credentials or survey records are in this package. The included 10-second video and six Likert statements are illustrative, not validated research instruments.

## 1. Install in the new worktree on macOS

In Terminal, outside Railway Console:

```bash
cd ~/Downloads/ai_survey_streamlit
git branch --show-current
# Must print streamlit-v3; stop if it prints main.
test "$(git branch --show-current)" = streamlit-v3 && unzip -o ~/Downloads/streamlit_v3_update.zip -d .
# If the old virtual environment is active, deactivate it first.
deactivate 2>/dev/null || true
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

The zip contains new/updated files, not a deletion script. Old FastAPI files in this branch do not run in Streamlit. After successful tests, you may remove them **on streamlit-v3 only**: `git rm app.py database.sql survey_config_runtime.py static/index.html static/style.css static/survey.js static/advertisement.mp4 .env.example`. If any of these are already absent, omit those paths. Do not delete the original worktree.

## 2. Create the isolated schema on existing TiDB (no new instance)

Open MySQL Workbench → Survey_Cloud. Open `database_v3.sql` (File → Open SQL Script), execute all statements. It creates `ai_survey_streamlit_db` and five tables: `study_quota`, `survey_configurations`, `participants`, `demographics`, `answers`. It does not alter or import `ai_survey_db`. The initial quota is 150 per arm for each phase. Before starting a phase you may set a smaller target for testing, e.g. `UPDATE ai_survey_streamlit_db.study_quota SET target_a=2,target_b=2 WHERE phase='demo';` only while that phase has no assigned participants. Never change quota mid-study without an approved protocol change. Demo, pilot and official remain separate.

For real deployment use restricted SQL accounts, not root. With the existing TiDB root connection, create two new accounts with strong distinct passwords of your own choosing; replace `YOUR_PREFIX` with the exact prefix from the TiDB Connect dialog and replace the password placeholders **before** executing. These examples must not be saved with real passwords in GitHub.

```sql
CREATE USER 'YOUR_PREFIX.survey_v3_app'@'%' IDENTIFIED BY 'REPLACE_WITH_NEW_RANDOM_PASSWORD_1';
GRANT SELECT, INSERT, UPDATE, DELETE ON ai_survey_streamlit_db.* TO 'YOUR_PREFIX.survey_v3_app'@'%';
CREATE USER 'YOUR_PREFIX.survey_v3_read'@'%' IDENTIFIED BY 'REPLACE_WITH_NEW_RANDOM_PASSWORD_2';
GRANT SELECT ON ai_survey_streamlit_db.* TO 'YOUR_PREFIX.survey_v3_read'@'%';
```

If your TiDB plan does not permit any statement, inspect the precise error. Do not grant global privileges or open an additional networking endpoint. Use public TLS endpoint; `certifi` supplies the CA bundle and certificate/hostname verification is always enabled. Existing TiDB public network rule must permit the hosting service; use scoped database users and strong passwords. The local demo can use the V3 app account for both apps; deploy the admin with the separate read-only account.

## 3. Local secrets and launch

```bash
cp -n .streamlit/secrets.example.toml .streamlit/secrets.toml
nano .streamlit/secrets.toml
```

Replace the user/password with your TiDB V3 app account. Set a random admin password >=16 characters. Leave `survey_phase = "demo"` and `name = "ai_survey_streamlit_db"`. Save nano with Ctrl+O, Enter, Ctrl+X. Do not share this file or paste secrets into chat.

```bash
python check_connection.py
python -m streamlit run streamlit_app.py --server.port 8501
```

Survey: http://localhost:8501. In a second Terminal:

```bash
cd ~/Downloads/ai_survey_streamlit
source .venv/bin/activate
python -m streamlit run admin_app.py --server.port 8502
```

Admin: http://localhost:8502. It asks for the admin password. The app only reads the V3 database. Names are optional, not exported by default; even pseudonymous data and birth years need protection. In local testing use fictitious information only.

## 4. Acceptance tests before pushing

- Consent No: no participant database record. Consent Yes: no arm assigned until profile submission.
- Complete profile then check video: A sees the label, B sees no label. Refresh in the same browser: group and step remain. Reload can reset unsaved form responses and video playback progress; committed steps persist.
- Skip to end of video: next button is blocked until the browser has played at least 95% and reached the end. Playback measurements are client-reported, not proof of attention. Check iOS/Android, embedded social browser, audio, overlay, fullscreen behavior and mobile layout. If browser storage is blocked the app explicitly stops, rather than silently generating another group. A new browser/device or clearing browser storage creates a new session; no invasive fingerprinting or guaranteed unique-person identification.
- Submit complete Likert answers; refresh and verify no duplicates. Check Dashboard, CSV and all five Excel tabs. Confirm unauthenticated admin is blocked.
- Test multiple browsers concurrently with a small demo quota. Verify expiry and late submissions. The lease is 30 minutes after the last *recorded backend action* (allocation, explicit renewal, video completion); unsaved form typing does not renew it. Expired users never switch arms. If no free slot exists, late submitted records are additional, not primary. Primary completion can be below target after withdrawals; new participants can fill released slots. No automatic promotion or deletion of late records. Distinct arms can have different completion rates and quota-forced allocation may correlate with time; report it and pre-specify analysis. 150 primary submissions per arm is not a guarantee of 150 eligible samples after quality review or sufficient recruitment before a date.
- Reboot the app and repeat refresh. Check DB persistence and available storage/usage. Do not release official link until all live tests pass.

The bundled offline tests exercise the service layer through a serialized SQLite adapter, including 300 concurrent-thread demo completions (150/150), duplicate requests, expiry/replacement, late completion, withdrawal, phase isolation, and Excel output. They do NOT test actual TiDB pessimistic locking, cloud networking, or actual browser/WebSocket/component playback. The runtime explicitly selects READ COMMITTED and pessimistic mode for every write transaction, locks the phase row, and checks quota within that transaction. The lock must be respected by all writers; do not run competing SQL writers or the old app against the V3 schema.

## 5. Push only the new branch

```bash
git branch --show-current
# must be streamlit-v3
git status --short
git check-ignore .streamlit/secrets.toml
# Stage explicitly; never git add secrets.
git add streamlit_app.py admin_app.py db.py config.py demographics.json randomization.py session_manager.py export_data.py survey_excel_runtime.py survey_config.json database_v3.sql check_connection.py requirements.txt README.md .gitignore .streamlit/config.toml .streamlit/secrets.example.toml .streamlit/survey.secrets.example.toml .streamlit/admin.secrets.example.toml session_component video_component tests
git diff --cached --name-only
# check: no secrets.toml, .env, CSV, Excel, or data.
git commit -m "V3.0 Streamlit survey with balanced completion quotas"
git push -u origin streamlit-v3
```

## 6. Streamlit Community Cloud (after local checks)

Sign in at https://share.streamlit.io using GitHub. Deploy from existing repo `dlinhnee/survey_videoAI`, branch `streamlit-v3`, main file `streamlit_app.py`, Python 3.13 if available (3.12 also suitable). Advanced settings → Secrets: paste contents based on `.streamlit/survey.secrets.example.toml` with actual V3 app account credentials; no admin password required in public app. Choose public sharing. Then deploy the second app from the same branch, main file `admin_app.py`, and set sharing to **Private**, only invite authorized team members. Admin secrets use `.streamlit/admin.secrets.example.toml` with read-only SQL account and separate admin password. Do not share the dashboard publicly; if private app allowance is unavailable, keep dashboard local. No Railway migration or extra database instance is required. Free hosting is subject to resource limits and sleeps after inactivity. Actual URLs are assigned by Streamlit. Do not turn off Railway until new public demo and private admin have passed live tests.

Docs: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy ; https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app ; https://docs.pingcap.com/tidbcloud/pessimistic-transaction/

## 7. Change study materials later

`survey_config.json` preserves existing demo AS/BA wording and adds consent/privacy/contact and a hash-named video reference. Before pilot/official, replace all placeholder materials, validate the scales and translation, approve eligibility/consent and data handling with the supervisor, especially if minors may participate. AI familiarity is deliberately asked after the outcome and manipulation items (to reduce priming). Do not expose the experimental group or hypothesis before the outcome items. Confirm whether an optional name is truly necessary and the year-of-birth field is approved. To change video, copy the new MP4 to `video_component/assets/<SHA256>.mp4`, update `video_file` and exact `video_duration` seconds in config; keep old assets for old sessions. A hash verifies file identity, not video suitability. Official phase is blocked unless `official_ready` is true and `research_contact` is filled; changing those values does not replace actual review. Pilot and official freeze their initial config revision in DB. Do not alter demographics or scoring during a phase. Export and analyze `quota_status=primary` only if this is the pre-specified primary sample definition; retain additional submissions and review attrition and quality. No automatic exclusion based on manipulation mismatch or Likert uniformity.
