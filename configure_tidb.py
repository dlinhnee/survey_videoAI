"""Import existing Streamlit credentials into a new, ignored local file."""
import argparse,json,os,tomllib
from pathlib import Path
from settings import ROOT
p=argparse.ArgumentParser();p.add_argument('source',type=Path);a=p.parse_args()
src=a.source.expanduser();dest=ROOT/'settings.local.toml'
if dest.exists():raise SystemExit('STOP: settings.local.toml already exists; edit it manually. No changes.')
try:cfg=tomllib.loads(src.read_text());db=cfg['database'];pw=str(cfg['admin_password'])
except (OSError,KeyError,ValueError):raise SystemExit('Could not read old database/admin settings. No file written.')
if db.get('name')!='ai_survey_streamlit_db' or not all(db.get(k) for k in ('host','port','user','password')) or len(pw)<16:raise SystemExit('Existing credentials incomplete or admin password <16 chars. No file written.')
j=lambda v:json.dumps(str(v),ensure_ascii=False)
lines=['db_mode = "tidb"','survey_phase = "demo"','secure_cookie = false','admin_password = '+j(pw),'target_per_cell = 75','','[database]']
for k in ('host','port','user','password','name'):lines.append(k+' = '+(str(int(db[k])) if k=='port' else j(db[k])))
fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as f:f.write('\n'.join(lines)+'\n')
print('Created private settings.local.toml. Phase: demo. No database changes.')
