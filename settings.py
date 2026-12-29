"""Server-only configuration. Local demo runs without a database account."""
from pathlib import Path
from dataclasses import dataclass
import os,tomllib

ROOT=Path(__file__).resolve().parent
PHASES=('demo','pilot','official')

@dataclass(frozen=True)
class Settings:
    phase:str
    mode:str
    database:dict
    sqlite_path:Path
    admin_password:str
    secure_cookie:bool
    target_per_cell:int

def on_vercel():
    return os.getenv('VERCEL')=='1' or os.getenv('SURVEY_HOST')=='vercel'


def clean_value(value):
    value = str(value).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1].strip()
    return value

def load_settings():
    cloud=on_vercel()
    path=ROOT/'settings.local.toml'
    cfg=tomllib.loads(path.read_text()) if path.exists() and not cloud else {}
    phase=clean_value(os.getenv('SURVEY_PHASE',str(cfg.get('survey_phase','demo')))).lower()
    mode=clean_value(os.getenv('DB_MODE',str(cfg.get('db_mode','sqlite')))).lower()
    if phase not in PHASES or mode not in ('sqlite','tidb'):raise ValueError('Invalid phase / DB_MODE')
    if cloud and mode!='tidb':raise ValueError('Vercel requires DB_MODE=tidb; SQLite must not be used in cloud')
    if cloud and os.getenv('VERCEL_ENV')=='preview' and phase!='demo':raise ValueError('Preview deployments must use demo phase')
    if mode=='sqlite' and phase!='demo':raise ValueError('SQLite is local demo only; use TiDB for pilot/official')
    db=dict(cfg.get('database',{}))
    for key,env in [('host','DB_HOST'),('port','DB_PORT'),('user','DB_USER'),('password','DB_PASSWORD'),('name','DB_NAME')]:
        if env in os.environ:db[key]=os.environ[env]
    for key in ('host','port','name'):
        if key in db:db[key]=clean_value(db[key])
    if mode=='tidb':
        if not all(db.get(k) for k in ('host','port','user','password','name')):raise ValueError('Missing TiDB configuration')
        if db['name']!='ai_survey_streamlit_db':raise ValueError('Expected existing ai_survey_streamlit_db')
        db['port']=int(db['port'])
    pw=os.getenv('ADMIN_PASSWORD',str(cfg.get('admin_password','')))
    if pw and len(pw)<16:raise ValueError('Admin password must have at least 16 characters')
    if (phase!='demo' or mode=='tidb') and not pw:raise ValueError('Set ADMIN_PASSWORD (16+ characters)')
    secure=clean_value(os.getenv('SECURE_COOKIE',str(cfg.get('secure_cookie',False)))).lower() in ('1','true','yes')
    if cloud and not secure:raise ValueError('Vercel requires SECURE_COOKIE=true')
    target=int(clean_value(os.getenv('TARGET_PER_CELL',str(cfg.get('target_per_cell',75)))))
    if not 1<=target<=10000:raise ValueError('Invalid target_per_cell')
    return Settings(phase,mode,db,ROOT/'data'/'demo.sqlite3',pw,secure,target)
