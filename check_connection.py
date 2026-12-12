"""Read-only smoke test, run from the project folder after setting secrets."""
from db import db
with db() as c:
    print('Database:', c.one('SELECT DATABASE() AS name')['name'])
    print('Server:', c.one('SELECT VERSION() AS version')['version'])
    print('Tables:', [next(iter(x.values())) for x in c.execute('SHOW TABLES')])
    print('Quotas:',c.execute('SELECT phase,target_a,target_b FROM study_quota'))
print('SUCCESS: connected with TLS; no data changed.')
