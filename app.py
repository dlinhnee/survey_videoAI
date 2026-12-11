"""AI video experiment — prototype. Run: python app.py"""
import csv
import io
import os
import secrets
import mysql.connector
from dotenv import load_dotenv
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response, Depends
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictInt

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
SECURE_COOKIE = os.getenv('SECURE_COOKIE', '0') == '1'
COOKIE = 'survey_session'
# Illustrative questions only. Replace with validated / translated instruments.
QUESTIONS = [
    ('AS1', 'Tôi hoài nghi về những thông tin được đưa ra trong quảng cáo này.'),
    ('AS2', 'Tôi nghi ngờ mức độ đáng tin cậy của các thông điệp trong quảng cáo này.'),
    ('AS3', 'Tôi cho rằng các tuyên bố trong quảng cáo này cần được kiểm chứng.'),
    ('BA1', 'Tôi có ấn tượng tích cực về thương hiệu trong quảng cáo.'),
    ('BA2', 'Tôi có thiện cảm với thương hiệu trong quảng cáo.'),
    ('BA3', 'Nhìn chung, tôi có thái độ thuận lợi đối với thương hiệu này.'),
]
KEYS = [k for k, _ in QUESTIONS]

# V1.3: demographic questions
DEMO_QUESTIONS = [{'id': 'age_group', 'text': 'Bạn thuộc nhóm tuổi nào?', 'options': [{'value': '18_24', 'label': '18–24'}, {'value': '25_34', 'label': '25–34'}, {'value': '35_44', 'label': '35–44'}, {'value': '45_54', 'label': '45–54'}, {'value': '55_plus', 'label': '55 trở lên'}, {'value': 'prefer_not', 'label': 'Không muốn trả lời'}]}, {'id': 'gender', 'text': 'Giới tính của bạn là gì?', 'options': [{'value': 'female', 'label': 'Nữ'}, {'value': 'male', 'label': 'Nam'}, {'value': 'other', 'label': 'Khác'}, {'value': 'prefer_not', 'label': 'Không muốn trả lời'}]}, {'id': 'education', 'text': 'Trình độ học vấn cao nhất đã hoàn thành của bạn?', 'options': [{'value': 'high_school_or_below', 'label': 'THPT hoặc thấp hơn'}, {'value': 'vocational_college', 'label': 'Trung cấp / Cao đẳng'}, {'value': 'bachelor', 'label': 'Đại học'}, {'value': 'postgraduate', 'label': 'Sau đại học'}, {'value': 'other', 'label': 'Khác'}, {'value': 'prefer_not', 'label': 'Không muốn trả lời'}]}, {'id': 'occupation', 'text': 'Tình trạng nghề nghiệp hiện tại của bạn?', 'options': [{'value': 'student', 'label': 'Học sinh / Sinh viên'}, {'value': 'employee', 'label': 'Người làm công'}, {'value': 'self_employed', 'label': 'Tự kinh doanh / Làm việc tự do'}, {'value': 'not_working', 'label': 'Hiện không đi làm'}, {'value': 'retired', 'label': 'Đã nghỉ hưu'}, {'value': 'other', 'label': 'Khác'}, {'value': 'prefer_not', 'label': 'Không muốn trả lời'}]}, {'id': 'ad_frequency', 'text': 'Bạn thường xuyên xem hoặc bắt gặp quảng cáo trực tuyến như thế nào?', 'options': [{'value': 'never', 'label': 'Không bao giờ'}, {'value': 'rarely', 'label': 'Hiếm khi'}, {'value': 'sometimes', 'label': 'Thỉnh thoảng'}, {'value': 'often', 'label': 'Thường xuyên'}, {'value': 'very_often', 'label': 'Rất thường xuyên'}, {'value': 'prefer_not', 'label': 'Không muốn trả lời'}]}, {'id': 'ai_familiarity', 'text': 'Bạn quen thuộc với nội dung do AI tạo ra ở mức độ nào?', 'options': [{'value': '1', 'label': '1 – Hoàn toàn không quen thuộc'}, {'value': '2', 'label': '2'}, {'value': '3', 'label': '3'}, {'value': '4', 'label': '4'}, {'value': '5', 'label': '5'}, {'value': '6', 'label': '6'}, {'value': '7', 'label': '7 – Rất quen thuộc'}, {'value': 'prefer_not', 'label': 'Không muốn trả lời'}]}]
DEMO_KEYS = [q['id'] for q in DEMO_QUESTIONS]
DEMO_ALLOWED = {q['id']: {o['value'] for o in q['options']} for q in DEMO_QUESTIONS}

def now():
    # MySQL DATETIME stores UTC by convention, without timezone metadata.
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

class Database:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, query, params=()):
        with self.conn.cursor(dictionary=True, buffered=True) as cursor:
            cursor.execute(query, params)
            return cursor.fetchall() if cursor.with_rows else []

    def one(self, query, params=()):
        rows = self.execute(query, params)
        return rows[0] if rows else None

    def executemany(self, query, params):
        with self.conn.cursor() as cursor:
            cursor.executemany(query, params)

@contextmanager
def db():
    conn = mysql.connector.connect(
        host=os.getenv('DB_HOST', '127.0.0.1'),
        port=int(os.getenv('DB_PORT', '3306')),
        user=os.getenv('DB_USER', 'root'),
        password=os.getenv('DB_PASSWORD', ''),
        database=os.getenv('DB_NAME', 'ai_survey_db'),
        **({
            'ssl_ca': os.getenv('DB_SSL_CA'),
            'ssl_verify_cert': True,
            'ssl_verify_identity': True,
        } if os.getenv('DB_SSL_CA') else {}),

        charset='utf8mb4',
        autocommit=False,
        connection_timeout=10,
    )
    try:
        yield Database(conn)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()

app = FastAPI(title='AI Video Survey', docs_url=None, redoc_url=None, openapi_url=None)
app.mount('/static', StaticFiles(directory=ROOT / 'static'), name='static')

@app.middleware('http')
async def protect(request: Request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Frame-Options'] = 'DENY'
    if not request.url.path.startswith('/static/'):
        response.headers['Cache-Control'] = 'no-store'
    return response

def participant(c, request, lock=False):
    sql = 'SELECT * FROM participants WHERE token=%s AND BINARY token=BINARY %s'
    if lock:
        sql += ' FOR UPDATE'
    token = request.cookies.get(COOKIE, '')
    if not token or len(token) != 43:
        return None
    return c.one(sql, (token, token))

# V1.6: versioned survey configuration
from survey_config_runtime import initialize
CONFIGS = {}
ACTIVE_REVISION = None

def init_config(export_only=False):
    global CONFIGS, ACTIVE_REVISION, KEYS
    ACTIVE_REVISION, CONFIGS = initialize(ROOT, db, STUDY_PHASE, QUESTIONS, export_only=export_only)
    KEYS = sorted({q['id'] for cfg in CONFIGS.values() for q in cfg['questions']}, key=lambda k: (0 if k.startswith('AS') else 1, int(k[2:])))

def config_for(p=None):
    return CONFIGS[p['config_revision'] if p else ACTIVE_REVISION]

def question_keys(p):
    return [q['id'] for q in config_for(p)['questions']]

def done_state(p):
    return {'step':'done', 'title':config_for(p)['title'], 'debriefing':config_for(p)['debriefing'], 'demo':p['study_phase']=='demo'}

@app.on_event('startup')
def initialize_survey_config():
    init_config()

def state(p):
    cfg = config_for(p)
    if p is None:
        return {'step':'consent', 'title':cfg['title'], 'introduction':cfg['introduction'], 'demo':STUDY_PHASE=='demo'}
    if p['submitted_at']:
        return done_state(p)
    if p['video_at']:
        return {'step':'questions', 'title':cfg['title'], 'questions':cfg['questions'], 'demographics':DEMO_QUESTIONS}
    result = {'step':'video', 'title':cfg['title'], 'video_url':cfg['video_url'], 'disclosure':p['condition']=='A'}
    if p['condition']=='A':
        result['ai_label'] = cfg['ai_label']
    return result

@app.get('/')
def index():
    return FileResponse(ROOT / 'static' / 'index.html')

@app.get('/api/state')
def get_state(request: Request):
    with db() as c:
        return state(participant(c, request))

class Consent(BaseModel):
    agreed: Literal[True]

# V1.5: research phases and quality review
PHASE_IDS = {'demo': 1, 'pilot': 2, 'official': 3}
STUDY_PHASE = os.getenv('SURVEY_PHASE', 'demo').strip().lower()
if STUDY_PHASE not in PHASE_IDS:
    raise RuntimeError('SURVEY_PHASE must be demo, pilot or official')

QUALITY_LABELS = {
    'not_submitted': 'Chưa gửi khảo sát',
    'video_not_recorded': 'Chưa ghi nhận xem xong video',
    'low_or_missing_coverage': 'Coverage thiếu hoặc dưới 95%',
    'missing_or_invalid_watch_time': 'Thời lượng phát thiếu hoặc không hợp lệ',
    'missing_or_invalid_answers': 'Thiếu hoặc sai điểm Likert',
    'missing_demographics': 'Thiếu dữ liệu nhân khẩu học',
    'manipulation_mismatch': 'Manipulation check khác kỳ vọng',
    'uniform_likert': 'Tất cả điểm Likert giống nhau',
    'invalid_timestamp_order': 'Thứ tự thời gian không hợp lệ',
}

def check_phase(phase):
    if phase != 'all' and phase not in PHASE_IDS:
        raise HTTPException(400, 'Unknown study phase')
    return phase

def elapsed_seconds(p):
    if p.get('submitted_at') is None or p.get('consent_at') is None:
        return None
    return (p['submitted_at'] - p['consent_at']).total_seconds()

def quality_flags(p, scores, demo):
    flags = []
    if not p.get('submitted_at'):
        flags.append('not_submitted')
        if not p.get('video_at'):
            flags.append('video_not_recorded')
        return flags
    if not p.get('video_at'):
        flags.append('video_not_recorded')
    if p.get('coverage') is None or not 0.95 <= p['coverage'] <= 1.001:
        flags.append('low_or_missing_coverage')
    if p.get('watch_seconds') is None or not 0 < p['watch_seconds'] <= 7200:
        flags.append('missing_or_invalid_watch_time')
    keys = question_keys(p)
    valid = bool(keys) and all(k in scores and isinstance(scores[k], int) and 1 <= scores[k] <= 7 for k in keys)
    if not valid:
        flags.append('missing_or_invalid_answers')
    if any(demo.get(k) not in DEMO_ALLOWED[k] for k in DEMO_KEYS):
        flags.append('missing_demographics')
    if p.get('manipulation') != ('yes' if p['condition'] == 'A' else 'no'):
        flags.append('manipulation_mismatch')
    if valid and len(keys) > 1 and len({scores[k] for k in keys}) == 1:
        flags.append('uniform_likert')
    times = [p.get(k) for k in ('consent_at','video_at','submitted_at')]
    times = [t for t in times if t is not None]
    if times != sorted(times):
        flags.append('invalid_timestamp_order')
    return flags

# V1.2: persistent permuted-block allocation
def allocate_condition(c):
    # The row lock lasts until db() commits the participant INSERT.
    # A rollback also rolls back consumption of the allocation slot.
    queue_id = PHASE_IDS[STUDY_PHASE]
    row = c.one('SELECT remaining FROM randomization_state WHERE id=%s FOR UPDATE', (queue_id,))
    if row is None:
        raise RuntimeError('Randomization state not initialized; run survey_block_update.py')
    remaining = row['remaining']
    if not isinstance(remaining, str) or any(g not in 'AB' for g in remaining):
        raise RuntimeError('Invalid randomization state')
    if not remaining:
        size = secrets.choice([4, 6, 8])
        block = ['A'] * (size // 2) + ['B'] * (size // 2)
        secrets.SystemRandom().shuffle(block)
        remaining = ''.join(block)
    group = remaining[0]
    c.execute('UPDATE randomization_state SET remaining=%s WHERE id=%s', (remaining[1:], queue_id))
    return group

@app.post('/api/start')
def start(body: Consent, request: Request, response: Response):
    if not body.agreed:
        raise HTTPException(400, 'Consent required')
    with db() as c:
        p = participant(c, request)
        if p is None:
            token = secrets.token_urlsafe(32)
            c.execute('INSERT INTO participants (id,token,`condition`,consent_at,study_phase,config_revision) VALUES (%s,%s,%s,%s,%s,%s)',
                      (secrets.token_hex(12), token, allocate_condition(c), now(), STUDY_PHASE, ACTIVE_REVISION))
            p = c.one('SELECT * FROM participants WHERE token=%s', (token,))
        response.set_cookie(COOKIE, p['token'], httponly=True, secure=SECURE_COOKIE,
                            samesite='strict', max_age=60*60*24*30)
        return state(p)

class Watch(BaseModel):
    watched_seconds: float = Field(gt=0, le=7200)
    coverage: float = Field(ge=0.95, le=1.001)
    ended: Literal[True]

@app.post('/api/video-complete')
def video_complete(body: Watch, request: Request):
    with db() as c:
        p = participant(c, request, lock=True)
        if not p:
            raise HTTPException(403, 'Consent required')
        if not p['video_at'] and not p['submitted_at']:
            c.execute('UPDATE participants SET video_at=%s, watch_seconds=%s, coverage=%s WHERE id=%s',
                      (now(), round(body.watched_seconds,2), round(min(body.coverage,1),4), p['id']))
        return state(c.one('SELECT * FROM participants WHERE id=%s', (p['id'],)))

class Submission(BaseModel):
    answers: dict[str, StrictInt]
    manipulation: Literal['yes','no','unsure']
    demographics: dict[str, str]

@app.post('/api/submit')
def submit(body: Submission, request: Request):
    if set(body.demographics) != set(DEMO_KEYS) or any(body.demographics[k] not in DEMO_ALLOWED[k] for k in DEMO_KEYS):
        raise HTTPException(400, 'Invalid demographic responses.')
    with db() as c:
        # Lock this participant row for the duration of the transaction.
        p = participant(c, request, lock=True)
        if not p or not p['video_at']:
            raise HTTPException(403, 'Watch the video first')
        if not p['submitted_at']:
            keys = question_keys(p)
            if set(body.answers) != set(keys) or any(not 1 <= x <= 7 for x in body.answers.values()):
                raise HTTPException(400, 'Please answer all questions (1–7).')
            c.executemany('INSERT INTO answers VALUES (%s,%s,%s)',
                          [(p['id'], k, body.answers[k]) for k in keys])
            c.execute('INSERT INTO demographics (participant_id,age_group,gender,education,occupation,ad_frequency,ai_familiarity) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                      (p['id'], *[body.demographics[k] for k in DEMO_KEYS]))
            c.execute('UPDATE participants SET submitted_at=%s, manipulation=%s WHERE id=%s',
                      (now(), body.manipulation, p['id']))
    return done_state(p)

@app.post('/api/withdraw')
def withdraw(request: Request, response: Response):
    with db() as c:
        p = participant(c, request, lock=True)
        if p:
            c.execute('DELETE FROM answers WHERE participant_id=%s', (p['id'],))
            c.execute('DELETE FROM participants WHERE id=%s', (p['id'],))
    response.delete_cookie(COOKIE, secure=SECURE_COOKIE, samesite='strict')
    return state(None)

def csv_text(phase='all'):
    check_phase(phase)
    out = io.StringIO()
    writer = csv.writer(out)
    fields = ['id','condition','consent_at','video_at','watch_seconds','coverage','submitted_at','manipulation']
    writer.writerow(['respondent_id','group','ai_disclosure','completed',*fields[2:],*KEYS,*DEMO_KEYS,'study_phase','elapsed_seconds','quality_flags','config_revision'])
    with db() as c:
        demos = {r['participant_id']: r for r in c.execute('SELECT * FROM demographics')}
        for p in c.execute('SELECT * FROM participants ORDER BY consent_at,id'):
            if phase != 'all' and p['study_phase'] != phase:
                continue
            scores = {r['item']: r['score'] for r in c.execute('SELECT item,score FROM answers WHERE participant_id=%s', (p['id'],))}
            writer.writerow([p['id'],p['condition'],int(p['condition']=='A'),int(bool(p['submitted_at'])),
                             *[p[k] for k in fields[2:]],*[scores.get(k,'') for k in KEYS],
                             *[demos.get(p['id'],{}).get(k,'') for k in DEMO_KEYS],
                             p['study_phase'],elapsed_seconds(p),
                             ';'.join(quality_flags(p,scores,demos.get(p['id'],{}))),p['config_revision']])
    return '\ufeff' + out.getvalue()

security = HTTPBasic(auto_error=False)

def require_admin(request: Request, credentials: HTTPBasicCredentials | None = Depends(security)):
    allow_remote = os.getenv('ADMIN_ALLOW_REMOTE', '0') == '1'
    is_local = request.client is not None and request.client.host in ('127.0.0.1', '::1', 'localhost')

    if not is_local and not allow_remote:
        raise HTTPException(403, 'Admin is available from the local computer only.')

    password = os.getenv('ADMIN_PASSWORD')

    if not password or (allow_remote and len(password) < 16):
        raise HTTPException(404, 'Admin password is not configured securely.')
    if not credentials or credentials.username != 'admin' or not secrets.compare_digest(credentials.password.encode(), password.encode()):
        raise HTTPException(401, 'Unauthorized', headers={'WWW-Authenticate':'Basic realm="Survey Admin"'})

@app.get('/admin/export', dependencies=[Depends(require_admin)])
def admin_export(phase: str = 'all'):
    check_phase(phase)
    return StreamingResponse(iter([csv_text(phase)]), media_type='text/csv; charset=utf-8',
                             headers={'Content-Disposition':f'attachment; filename=survey_responses_{phase}.csv'})

# V1.7: Excel export
@app.get('/admin/export.xlsx', dependencies=[Depends(require_admin)])
def admin_export_excel(phase: str = 'all'):
    check_phase(phase)
    from survey_excel_runtime import workbook_bytes
    payload = workbook_bytes(csv_text(phase), CONFIGS, QUALITY_LABELS, phase)
    return Response(content=payload, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition':f'attachment; filename=survey_responses_{phase}.xlsx'})

@app.get('/admin/codebook', dependencies=[Depends(require_admin)])
def admin_codebook():
    import json
    return Response(json.dumps(CONFIGS,ensure_ascii=False,indent=2), media_type='application/json', headers={'Content-Disposition':'attachment; filename=survey_codebook.json'})

@app.get('/admin', dependencies=[Depends(require_admin)])
def admin_dashboard(phase: str = 'all'):
    check_phase(phase)
    from html import escape
    from fastapi.responses import HTMLResponse
    with db() as c:
        people = c.execute('SELECT id, `condition`, consent_at, video_at, watch_seconds, coverage, submitted_at, manipulation, study_phase, config_revision FROM participants ORDER BY consent_at DESC,id DESC')
        answers = c.execute('SELECT participant_id,item,score FROM answers')
        demos = {r['participant_id']: r for r in c.execute('SELECT * FROM demographics')}
    scores = {}
    for a in answers:
        scores.setdefault(a['participant_id'], {})[a['item']] = a['score']
    people = [p for p in people if phase == 'all' or p['study_phase'] == phase]
    completed = [p for p in people if p['submitted_at'] is not None]
    flags_by_id = {p['id']: quality_flags(p,scores.get(p['id'],{}),demos.get(p['id'],{})) for p in people}
    total = len(people)
    n = len(completed)
    def esc(value):
        return escape(str(value)) if value is not None else '—'
    def pct(num, den):
        return f'{100*num/den:.1f}%' if den else '—'
    def mean(values):
        return f'{sum(values)/len(values):.2f}' if values else '—'
    def construct(p, prefix):
        keys = [k for k in question_keys(p) if k.startswith(prefix)]
        s = scores.get(p['id'], {})
        return mean([s[k] for k in keys]) if keys and all(k in s for k in keys) else '—'
    watched = [p['watch_seconds'] for p in completed if p['watch_seconds'] is not None]
    cards = ''.join(f'<div class="metric"><small>{label}</small><strong>{value}</strong></div>' for label,value in [
        ('Tổng lượt đồng ý',total),('Đã gửi khảo sát',n),('Tỷ lệ hoàn thành',pct(n,total)),('Phát video TB (giây)',mean(watched))])
    group_rows = []
    for group, label, expected in [('A','Có nhãn AI','yes'),('B','Không có nhãn AI','no')]:
        started = [p for p in people if p['condition']==group]
        done = [p for p in completed if p['condition']==group]
        counts = [sum(p['manipulation']==v for p in done) for v in ('yes','no','unsure')]
        correct = sum(p['manipulation']==expected for p in done)
        share = 100*len(started)/total if total else 0
        group_rows.append(f'<tr><td><b>{group}</b> · {label}</td><td>{len(started)}<div class="bar"><i style="width:{share:.2f}%"></i></div></td><td>{len(done)}</td><td>{pct(len(done),len(started))}</td><td>{counts[0]} / {counts[1]} / {counts[2]}</td><td>{pct(correct,len(done))}</td></tr>')
    detail_rows = []
    for p in people[:100]:
        row_scores = scores.get(p['id'], {})
        status = 'Đã gửi' if p['submitted_at'] else ('Đã xem video' if p['video_at'] else 'Chưa xem xong')
        cells = [p['id'],p['study_phase'],p['config_revision'],p['condition'],status,elapsed_seconds(p),'; '.join(flags_by_id[p['id']]) or '—',p['consent_at'],p['submitted_at'],p['watch_seconds'],
                 pct(p['coverage'],1) if p['coverage'] is not None else '—',p['manipulation'],
                 *[row_scores.get(k) for k in KEYS],construct(p,'AS'),construct(p,'BA'),
                 *[demos.get(p['id'],{}).get(k) for k in DEMO_KEYS]]
        detail_rows.append('<tr>'+''.join(f'<td>{esc(v)}</td>' for v in cells)+'</tr>')
    headers = ['Respondent ID','Giai đoạn','Phiên bản','Nhóm','Trạng thái','Tổng giây','Cờ kiểm tra','Đồng ý (UTC)','Gửi (UTC)','Giây phát','Coverage','Nhận thấy nhãn',*KEYS,'AS mean*','BA mean*',*DEMO_KEYS]
    head = ''.join(f'<th>{esc(h)}</th>' for h in headers)
    details = ''.join(detail_rows) or f'<tr><td colspan="{len(headers)}">Chưa có dữ liệu.</td></tr>'
    html = '''<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Research Admin</title><style>
    *{box-sizing:border-box}body{margin:0;background:#f3f6f8;color:#183442;font:15px/1.5 system-ui,sans-serif}main{max-width:1240px;margin:auto;padding:28px 18px 56px}header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:16px;margin-bottom:20px}h1{font-size:clamp(25px,4vw,36px);line-height:1.2;margin:4px 0}h2{font-size:19px;margin:0 0 14px}p{margin:8px 0;color:#536775}small{color:#536775}.eyebrow{font-size:12px;letter-spacing:2px;font-weight:700;color:#17685f}.actions{display:flex;flex-wrap:wrap;gap:8px}a{color:#17685f}.btn{border:1px solid #17685f;border-radius:8px;padding:10px 14px;text-decoration:none;font-weight:650;background:white}.primary{background:#17685f;color:white}.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:16px 0}.metric,section{background:white;border:1px solid #dce5e8;border-radius:12px;padding:18px}.metric strong{display:block;font-size:30px;line-height:1.4;font-variant-numeric:tabular-nums}section{margin-top:16px}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}td,th{text-align:left;border-bottom:1px solid #e5ecee;padding:11px 10px;white-space:nowrap}th{background:#edf3f4;color:#405865}.bar{width:90px;height:6px;background:#e5ecee;margin-top:5px;border-radius:3px;overflow:hidden}.bar i{display:block;background:#17685f;height:100%}.note{font-size:12px;color:#536775}.warn{border-left:3px solid #bd8b2f;padding-left:12px}@media(max-width:720px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.metric,section{padding:13px}main{padding:18px 12px}.metric strong{font-size:25px}}
    /* V1.4: admin table readability */
    main{max-width:1440px}.scroll{border:1px solid #e5ecee;border-radius:8px;overscroll-behavior-x:contain}.scroll:focus-visible{outline:3px solid #647e99;outline-offset:2px}td,th{padding:9px 9px}tbody tr:nth-child(even){background:#f7f9fa}tbody tr:hover{background:#eef3f6}.detail-scroll{max-height:65vh;overflow:auto}.detail-scroll th{position:sticky;top:0;z-index:2}.detail-scroll th:first-child,.detail-scroll td:first-child{position:sticky;left:0;min-width:135px;max-width:150px;white-space:normal;overflow-wrap:anywhere;background:#fff;box-shadow:2px 0 3px #18344212;z-index:1}.detail-scroll th:first-child{background:#edf3f4;z-index:3}.detail-scroll tbody tr:nth-child(even) td:first-child{background:#f7f9fa}@media(max-width:600px){.detail-scroll th:first-child,.detail-scroll td:first-child{position:static;min-width:110px}.detail-scroll th:first-child{position:sticky;top:0}.detail-scroll{max-height:60vh}.metric strong{font-size:24px}}
    </style></head><body><main><header><div><div class="eyebrow">RESEARCH ADMIN · V1.7</div><h1>Quản lý khảo sát thực nghiệm</h1><p>AI Disclosure · Advertising Skepticism · Brand Attitude</p></div><nav class="actions"><a class="btn" href="/admin">Làm mới</a><a class="btn primary" href="/admin/export">Tải CSV</a><a class="btn" href="/">Mở khảo sát</a></nav></header>'''
    labels = {'all':'Tất cả','demo':'Demo','pilot':'Pilot','official':'Official'}
    links = ' '.join(f'<a class="btn" href="/admin?phase={key}"'+(' aria-current="page" style="background:#e5eef0"' if key==phase else '')+f'>{label}</a>' for key,label in labels.items())
    flagged = sum(bool(flags_by_id[p['id']]) for p in completed)
    html = html.replace('href="/admin/export"', f'href="/admin/export?phase={phase}"').replace('href="/admin"', f'href="/admin?phase={phase}"')
    html += f'<section><h2>Giai đoạn thu thập</h2><p>Đang nhận lượt mới: <b>{labels[STUDY_PHASE]}</b> · Đang xem: <b>{labels[phase]}</b></p><nav class="actions">{links}</nav><p class="note">Mỗi lượt được gắn giai đoạn khi đồng ý tham gia. CSV theo bộ lọc hiện tại. Các lượt trước V1.5 được gắn Demo; mỗi giai đoạn có hàng đợi A/B riêng.</p></section>'
    html += f'<section><h2>Cấu hình khảo sát</h2><p>Phiên bản đang nhận lượt mới: <code>{esc(ACTIVE_REVISION)}</code></p><p>{esc(config_for()["title"])} · {len(config_for()["questions"])} câu Likert</p><nav class="actions"><a class="btn" href="/admin/codebook">Tải cấu hình các phiên bản (JSON)</a></nav><p class="note">Chỉnh survey_config.json khi server dừng. Không gộp điểm giữa các phiên bản nếu nội dung khác nhau. Dữ liệu legacy-v15 là dữ liệu cũ, không xác minh được chính xác video lịch sử.</p></section>'
    html += f'<section><h2>Xuất Excel (.xlsx)</h2><nav class="actions"><a class="btn" href="/admin/export.xlsx?phase={phase}">Tải Excel</a></nav><p class="note">Theo bộ lọc hiện tại; gồm Responses, Demographics, Quality Flags, Codebook, Summary. Không tự động loại mẫu.</p></section>'
    quality_rows = ''.join(f'<tr><td>{esc(code)}</td><td>{esc(label)}</td><td>{sum(code in flags for flags in flags_by_id.values())}</td></tr>' for code,label in QUALITY_LABELS.items())
    html += f'<section><h2>Kiểm tra chất lượng dữ liệu</h2><p><b>{flagged} / {n}</b> lượt đã gửi có ít nhất một cờ kiểm tra; {total-n} lượt chưa gửi.</p><div class="scroll"><table><thead><tr><th>Mã cờ</th><th>Ý nghĩa</th><th>Số lượt</th></tr></thead><tbody>{quality_rows}</tbody></table></div><p class="note">Cờ chỉ hỗ trợ rà soát, có thể trùng nhau; không tự động loại hay xóa mẫu. Điểm đồng nhất và manipulation check sai không tự chứng minh phản hồi kém chất lượng. Không đặt ngưỡng tốc độ trả lời; tổng thời gian gồm cả thời gian nghỉ. prefer_not là lựa chọn hợp lệ.</p></section>'
    html += f'<div class="metrics">{cards}</div><section><h2>Phân nhóm thực nghiệm</h2><div class="scroll"><table><thead><tr><th>Nhóm</th><th>Đã phân</th><th>Đã gửi</th><th>Hoàn thành</th><th>Check: Có / Không / Không chắc</th><th>Check đúng kỳ vọng</th></tr></thead><tbody>{"".join(group_rows)}</tbody></table></div><p class="note">Phân nhóm ngẫu nhiên theo khối 1:1 (4, 6 hoặc 8 lượt) kể từ V1.2. Dữ liệu cũ và người bỏ cuộc có thể làm tổng số hai nhóm chênh lệch. Manipulation check chỉ mang tính theo dõi, không tự động loại mẫu.</p></section>'
    html += f'<section><h2>Dữ liệu người tham gia</h2><p>Hiển thị {min(total,100)} / {total} lượt gần nhất. CSV chứa toàn bộ lượt thuộc giai đoạn đang lọc, bao gồm lượt chưa hoàn thành.</p><p class="note">Cuộn ngang để xem các cột còn lại; mã người tham gia được giữ cố định trên màn hình rộng.</p><div class="scroll detail-scroll" tabindex="0" role="region" aria-label="Bảng dữ liệu người tham gia"><table><thead><tr>{head}</tr></thead><tbody>{details}</tbody></table></div><p class="note">* Điểm trung bình AS/BA chỉ là trung bình thô các item demo, chưa phải thang đo kiểm định. Các cột nhân khẩu học dùng mã lựa chọn; prefer_not = không muốn trả lời; trống = dữ liệu trước V1.3 hoặc chưa gửi. Dữ liệu phát video do trình duyệt báo cáo, không chứng minh mức độ chú ý. Thời gian lưu theo UTC.</p></section></main></body></html>'
    return HTMLResponse(html)

if __name__ == '__main__':
    if len(sys.argv)>1 and sys.argv[1]=='export':
        init_config(export_only=True)
        dest = ROOT / 'data' / 'survey_responses.csv'
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(csv_text(), encoding='utf-8')
        print(f'Exported: {dest}')
    else:
        with db() as c:
            c.execute('SELECT id FROM participants LIMIT 1')
            c.execute('SELECT participant_id FROM answers LIMIT 1')
            c.execute('SELECT participant_id FROM demographics LIMIT 1')
        import uvicorn
        uvicorn.run(app, host='0.0.0.0', port=int(os.getenv('PORT','8000')))
