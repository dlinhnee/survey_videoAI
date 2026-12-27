from settings import load_settings
from storage import Database
s=load_settings()
try:
    d=Database(s)
    with d.db() as c:
        q=c.execute('SELECT phase,target_per_cell FROM v40_quota ORDER BY phase')
    print('SUCCESS:',s.mode,'V4 quota:',q)
except Exception as e:
    print('FAILED:',type(e).__name__,'— check settings, network and database_v40.sql. No remote schema/data changes.')
    raise SystemExit(1)
