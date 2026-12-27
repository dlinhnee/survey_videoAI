# V4.0 validation (local)
- 6 automated tests passed, including 450 full simulated sessions on a temporary SQLite database (20 worker threads), all 6 cells with exactly 75 primary completions.
- Screening, stale submissions/resume, fixed 30-minute reservations, additional late submissions, phase isolation and withdrawal checked.
- API checks: protected admin, inaccessible unassigned video, HTTP Range 206, resume, final confirmation, repeated submission, and Excel download.
- 39 questionnaire items; BR1 immediately before MC1/MC2; general brand wording in BA; official mode blocked pending approval.
- Original 6 delivered temporary MP4s included unchanged under SHA-256 filenames; file hashes verified at startup.
- Excel/CSV export syntax and raw values checked; JavaScript syntax checks passed.
- Real TiDB Cloud credentials/network, production hosting, and interactive desktop/mobile browser rendering are NOT verified here. Local Chromium binary was unavailable; perform the checklist on a Mac and phone. The SQLite simulation is not a production concurrent-load guarantee.
