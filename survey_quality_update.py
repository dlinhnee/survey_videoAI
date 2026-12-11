"""V1.5: phase separation and non-destructive data-quality flags.
Run from ai_survey_mysql with server stopped. No extra packages required.
Switch phase: python survey_quality_update.py --phase demo|pilot|official
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

MARKER = '# V1.5: research phases and quality review'
PHASES = ('demo', 'pilot', 'official')
COLUMN = "study_phase ENUM('demo','pilot','official') NOT NULL DEFAULT 'demo'"
SEED = "INSERT INTO randomization_state (id,remaining) VALUES (1,''),(2,''),(3,'') ON DUPLICATE KEY UPDATE id=id"
HELPERS = '''# V1.5: research phases and quality review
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
    valid = bool(KEYS) and all(k in scores and isinstance(scores[k], int) and 1 <= scores[k] <= 7 for k in KEYS)
    if not valid:
        flags.append('missing_or_invalid_answers')
    if any(demo.get(k) not in DEMO_ALLOWED[k] for k in DEMO_KEYS):
        flags.append('missing_demographics')
    if p.get('manipulation') != ('yes' if p['condition'] == 'A' else 'no'):
        flags.append('manipulation_mismatch')
    if valid and len(KEYS) > 1 and len({scores[k] for k in KEYS}) == 1:
        flags.append('uniform_likert')
    times = [p.get(k) for k in ('consent_at','video_at','submitted_at')]
    times = [t for t in times if t is not None]
    if times != sorted(times):
        flags.append('invalid_timestamp_order')
    return flags

'''

def once(s, old, new):
    if s.count(old) != 1:
        raise ValueError('Unexpected source anchor: ' + old[:110])
    return s.replace(old, new, 1)


def patch(s):
    if MARKER in s:
        return s
    if not all(x in s for x in ('# V1.2: persistent permuted-block allocation', '# V1.3: demographic questions', '/* V1.4: admin table readability */')):
        raise ValueError('V1.1 through V1.4 must be installed first.')
    s = once(s, '# V1.2: persistent permuted-block allocation', HELPERS + '# V1.2: persistent permuted-block allocation')
    s = once(s, "row = c.one('SELECT remaining FROM randomization_state WHERE id=1 FOR UPDATE')", "queue_id = PHASE_IDS[STUDY_PHASE]\n    row = c.one('SELECT remaining FROM randomization_state WHERE id=%s FOR UPDATE', (queue_id,))")
    s = once(s, "c.execute('UPDATE randomization_state SET remaining=%s WHERE id=1', (remaining[1:],))", "c.execute('UPDATE randomization_state SET remaining=%s WHERE id=%s', (remaining[1:], queue_id))")
    s = once(s, "INSERT INTO participants (id,token,`condition`,consent_at) VALUES (%s,%s,%s,%s)", "INSERT INTO participants (id,token,`condition`,consent_at,study_phase) VALUES (%s,%s,%s,%s,%s)")
    s = once(s, '(secrets.token_hex(12), token, allocate_condition(c), now()))', '(secrets.token_hex(12), token, allocate_condition(c), now(), STUDY_PHASE))')
    # Old sessions retain their original phase. No reallocation or relabeling.
    s = once(s, 'def csv_text():\n    out', "def csv_text(phase='all'):\n    check_phase(phase)\n    out")
    s = once(s, "*fields[2:],*KEYS,*DEMO_KEYS])", "*fields[2:],*KEYS,*DEMO_KEYS,'study_phase','elapsed_seconds','quality_flags'])")
    s = once(s, "        for p in c.execute('SELECT * FROM participants ORDER BY consent_at,id'):", "        for p in c.execute('SELECT * FROM participants ORDER BY consent_at,id'):\n            if phase != 'all' and p['study_phase'] != phase:\n                continue")
    s = once(s, "*[demos.get(p['id'],{}).get(k,'') for k in DEMO_KEYS]])", "*[demos.get(p['id'],{}).get(k,'') for k in DEMO_KEYS],\n                             p['study_phase'],elapsed_seconds(p),\n                             ';'.join(quality_flags(p,scores,demos.get(p['id'],{})))])")
    s = once(s, "def admin_export():\n    return StreamingResponse(iter([csv_text()]), media_type='text/csv; charset=utf-8',\n                             headers={'Content-Disposition':'attachment; filename=survey_responses.csv'})", "def admin_export(phase: str = 'all'):\n    check_phase(phase)\n    return StreamingResponse(iter([csv_text(phase)]), media_type='text/csv; charset=utf-8',\n                             headers={'Content-Disposition':f'attachment; filename=survey_responses_{phase}.csv'})")
    s = once(s, 'def admin_dashboard():\n    from html', "def admin_dashboard(phase: str = 'all'):\n    check_phase(phase)\n    from html")
    s = once(s, 'SELECT id, `condition`, consent_at, video_at, watch_seconds, coverage, submitted_at, manipulation FROM participants ORDER BY consent_at DESC,id DESC', 'SELECT id, `condition`, consent_at, video_at, watch_seconds, coverage, submitted_at, manipulation, study_phase FROM participants ORDER BY consent_at DESC,id DESC')
    s = once(s, "    completed = [p for p in people if p['submitted_at'] is not None]", "    people = [p for p in people if phase == 'all' or p['study_phase'] == phase]\n    completed = [p for p in people if p['submitted_at'] is not None]\n    flags_by_id = {p['id']: quality_flags(p,scores.get(p['id'],{}),demos.get(p['id'],{})) for p in people}")
    s = once(s, "        cells = [p['id'],p['condition'],status,", "        cells = [p['id'],p['study_phase'],p['condition'],status,elapsed_seconds(p),'; '.join(flags_by_id[p['id']]) or '—',")
    s = once(s, "headers = ['Respondent ID','Nhóm','Trạng thái',", "headers = ['Respondent ID','Giai đoạn','Nhóm','Trạng thái','Tổng giây','Cờ kiểm tra',")
    s = once(s, 'RESEARCH ADMIN · V1.4', 'RESEARCH ADMIN · V1.5')
    s = once(s, '<p class="warn">Bản thử nghiệm: dữ liệu pilot và dữ liệu demo chưa được tách riêng. Không dùng trực tiếp cho phân tích chính thức.</p>', '')
    s = once(s, "    html += f'<div class=\"metrics\">{cards}", '''    labels = {'all':'Tất cả','demo':'Demo','pilot':'Pilot','official':'Official'}
    links = ' '.join(f'<a class="btn" href="/admin?phase={key}"'+(' aria-current="page" style="background:#e5eef0"' if key==phase else '')+f'>{label}</a>' for key,label in labels.items())
    flagged = sum(bool(flags_by_id[p['id']]) for p in completed)
    html = html.replace('href="/admin/export"', f'href="/admin/export?phase={phase}"').replace('href="/admin"', f'href="/admin?phase={phase}"')
    html += f'<section><h2>Giai đoạn thu thập</h2><p>Đang nhận lượt mới: <b>{labels[STUDY_PHASE]}</b> · Đang xem: <b>{labels[phase]}</b></p><nav class="actions">{links}</nav><p class="note">Mỗi lượt được gắn giai đoạn khi đồng ý tham gia. CSV theo bộ lọc hiện tại. Các lượt trước V1.5 được gắn Demo; mỗi giai đoạn có hàng đợi A/B riêng.</p></section>'
    quality_rows = ''.join(f'<tr><td>{esc(code)}</td><td>{esc(label)}</td><td>{sum(code in flags for flags in flags_by_id.values())}</td></tr>' for code,label in QUALITY_LABELS.items())
    html += f'<section><h2>Kiểm tra chất lượng dữ liệu</h2><p><b>{flagged} / {n}</b> lượt đã gửi có ít nhất một cờ kiểm tra; {total-n} lượt chưa gửi.</p><div class="scroll"><table><thead><tr><th>Mã cờ</th><th>Ý nghĩa</th><th>Số lượt</th></tr></thead><tbody>{quality_rows}</tbody></table></div><p class="note">Cờ chỉ hỗ trợ rà soát, có thể trùng nhau; không tự động loại hay xóa mẫu. Điểm đồng nhất và manipulation check sai không tự chứng minh phản hồi kém chất lượng. Không đặt ngưỡng tốc độ trả lời; tổng thời gian gồm cả thời gian nghỉ. prefer_not là lựa chọn hợp lệ.</p></section>'
    html += f'<div class="metrics">{cards}''')
    s = once(s, 'CSV chứa toàn bộ lượt, bao gồm lượt chưa hoàn thành.', 'CSV chứa toàn bộ lượt thuộc giai đoạn đang lọc, bao gồm lượt chưa hoàn thành.')
    return s


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as f:
        f.write(data)
        tmp = Path(f.name)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def prepare(root):
    names = ['app.py', 'database.sql', '.gitignore']
    original = {name: (root/name).read_text(encoding='utf-8') for name in names}
    updated = original.copy()
    updated['app.py'] = patch(original['app.py'])
    compile(updated['app.py'], str(root/'app.py'), 'exec')
    schema = original['database.sql']
    if 'study_phase ENUM' not in schema:
        schema = once(schema, "    manipulation ENUM('yes','no','unsure')\n", "    manipulation ENUM('yes','no','unsure'),\n    " + COLUMN + '\n')
    if SEED not in schema:
        schema += '\n-- V1.5 independent allocation queues (demo, pilot, official)\n' + SEED + ';\n'
    updated['database.sql'] = schema
    for rule in ('.v15-backup-*/', '.env', '.env.save', 'data/', '*.bak'):
        if rule not in updated['.gitignore'].splitlines():
            updated['.gitignore'] += '\n'+rule+'\n'
    return original, updated


def migrate(root):
    import mysql.connector
    from dotenv import load_dotenv
    load_dotenv(root/'.env')
    conn = mysql.connector.connect(host=os.getenv('DB_HOST','127.0.0.1'), port=int(os.getenv('DB_PORT','3306')), user=os.getenv('DB_USER','root'), password=os.getenv('DB_PASSWORD',''), database=os.getenv('DB_NAME','ai_survey_db'), charset='utf8mb4', autocommit=False, connection_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT participant_id FROM demographics LIMIT 1'); cur.fetchall()
            cur.execute('SELECT remaining FROM randomization_state WHERE id=1'); row=cur.fetchone()
            if not row or not isinstance(row[0], str) or any(g not in 'AB' for g in row[0]):
                raise RuntimeError('V1.2 demo allocation missing or invalid')
            cur.execute("SELECT COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='participants' AND COLUMN_NAME='study_phase'")
            row = cur.fetchone()
            if row is None:
                cur.execute('ALTER TABLE participants ADD COLUMN '+COLUMN)
            elif row[0].lower() != "enum('demo','pilot','official')" or row[1] != 'NO' or row[2] != 'demo':
                raise RuntimeError('Existing study_phase column is incompatible; do not overwrite it.')
            cur.execute(SEED)
            cur.execute('SELECT id,remaining FROM randomization_state WHERE id IN (1,2,3)')
            queues = cur.fetchall()
            if len(queues) != 3 or any(not isinstance(q,str) or any(g not in 'AB' for g in q) for _,q in queues):
                raise RuntimeError('Invalid phase allocation queues')
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=PHASES, help='Set phase for new participants (server must be stopped)')
    args = parser.parse_args()
    root = Path.cwd()
    if not (root/'.env').is_file() or not (root/'app.py').is_file():
        sys.exit('Open the existing ai_survey_mysql folder first.')
    from dotenv import dotenv_values, set_key
    if args.phase:
        if MARKER not in (root/'app.py').read_text(encoding='utf-8'):
            sys.exit('Install V1.5 first.')
        if args.phase == 'official':
            print('Official is for validated, final survey only. Existing data and sessions keep their original phase.')
            if input('Type OFFICIAL to confirm: ').strip() != 'OFFICIAL':
                sys.exit('Phase unchanged.')
        set_key(str(root/'.env'), 'SURVEY_PHASE', args.phase, quote_mode='never')
        print('Phase for new participants:',args.phase,'| Restart: python app.py')
        return
    try:
        original, updated = prepare(root)
        phase = os.getenv('SURVEY_PHASE', dotenv_values(root/'.env').get('SURVEY_PHASE') or 'demo').strip().lower()
        if phase not in PHASES:
            raise ValueError('Invalid SURVEY_PHASE in configuration')
    except (OSError, ValueError, SyntaxError) as exc:
        sys.exit('No files changed: '+str(exc))
    migrate(root)
    changed = [n for n in original if original[n] != updated[n]]
    if changed:
        backup = Path(tempfile.mkdtemp(prefix='.v15-backup-',dir=root))
        for n in changed:
            (backup/n).write_text(original[n],encoding='utf-8')
        written=[]
        try:
            for n in changed:
                atomic_write(root/n, updated[n]); written.append(n)
        except BaseException:
            for n in written: atomic_write(root/n,original[n])
            raise
        print('Backup:', backup.name)
    if not dotenv_values(root/'.env').get('SURVEY_PHASE'):
        set_key(str(root/'.env'),'SURVEY_PHASE','demo',quote_mode='never')
    print('V1.5 installed: phase separation and non-destructive quality flags.')
    print('Existing answers preserved; pre-V1.5 participants classified as demo.')
    print('Restart: python app.py | Admin: http://localhost:8000/admin')

if __name__ == '__main__':
    main()
