"""V1.3 demographics installer. Run from existing ai_survey_mysql folder, server stopped."""
import os
import sys
import tempfile
from pathlib import Path

MARKER = '# V1.3: demographic questions'
FIELDS = {
    'age_group': ('Bạn thuộc nhóm tuổi nào?', [('18_24','18–24'),('25_34','25–34'),('35_44','35–44'),('45_54','45–54'),('55_plus','55 trở lên')]),
    'gender': ('Giới tính của bạn là gì?', [('female','Nữ'),('male','Nam'),('other','Khác')]),
    'education': ('Trình độ học vấn cao nhất đã hoàn thành của bạn?', [('high_school_or_below','THPT hoặc thấp hơn'),('vocational_college','Trung cấp / Cao đẳng'),('bachelor','Đại học'),('postgraduate','Sau đại học'),('other','Khác')]),
    'occupation': ('Tình trạng nghề nghiệp hiện tại của bạn?', [('student','Học sinh / Sinh viên'),('employee','Người làm công'),('self_employed','Tự kinh doanh / Làm việc tự do'),('not_working','Hiện không đi làm'),('retired','Đã nghỉ hưu'),('other','Khác')]),
    'ad_frequency': ('Bạn thường xuyên xem hoặc bắt gặp quảng cáo trực tuyến như thế nào?', [('never','Không bao giờ'),('rarely','Hiếm khi'),('sometimes','Thỉnh thoảng'),('often','Thường xuyên'),('very_often','Rất thường xuyên')]),
    'ai_familiarity': ('Bạn quen thuộc với nội dung do AI tạo ra ở mức độ nào?', [('1','1 – Hoàn toàn không quen thuộc'),('2','2'),('3','3'),('4','4'),('5','5'),('6','6'),('7','7 – Rất quen thuộc')]),
}
KEYS = tuple(FIELDS)
DDL = '''CREATE TABLE IF NOT EXISTS demographics (
    participant_id CHAR(24) NOT NULL PRIMARY KEY,
    age_group VARCHAR(32) NOT NULL,
    gender VARCHAR(32) NOT NULL,
    education VARCHAR(32) NOT NULL,
    occupation VARCHAR(32) NOT NULL,
    ad_frequency VARCHAR(32) NOT NULL,
    ai_familiarity VARCHAR(32) NOT NULL,
    CONSTRAINT fk_demo_participant FOREIGN KEY (participant_id)
        REFERENCES participants(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4'''
BLOCK_DDL = '''CREATE TABLE IF NOT EXISTS randomization_state (
    id TINYINT UNSIGNED PRIMARY KEY,
    remaining VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin NOT NULL
) ENGINE=InnoDB;
INSERT INTO randomization_state (id,remaining) VALUES (1,'')
    ON DUPLICATE KEY UPDATE id=id;'''


def replace_once(src, old, new):
    if src.count(old) != 1:
        raise ValueError('Unexpected source anchor: ' + old[:100])
    return src.replace(old, new, 1)


def patch_app(src):
    if MARKER in src:
        if 'INSERT INTO demographics' not in src or '*DEMO_KEYS' not in src:
            raise ValueError('Existing V1.3 code appears incomplete.')
        return src
    if 'def allocate_condition(c):' not in src or 'def admin_dashboard():' not in src:
        raise ValueError('Install V1.1 Admin and V1.2 Block Randomization first.')
    questions = [{'id': key, 'text': question, 'options': [{'value': v, 'label': l} for v,l in opts + [('prefer_not','Không muốn trả lời')]]} for key,(question,opts) in FIELDS.items()]
    helper = f"\n{MARKER}\nDEMO_QUESTIONS = {questions!r}\nDEMO_KEYS = [q['id'] for q in DEMO_QUESTIONS]\nDEMO_ALLOWED = {{q['id']: {{o['value'] for o in q['options']}} for q in DEMO_QUESTIONS}}\n"
    src = replace_once(src, 'KEYS = [k for k, _ in QUESTIONS]\n', 'KEYS = [k for k, _ in QUESTIONS]\n'+helper)
    src = replace_once(src, "'questions': [{'id': k, 'text': v} for k,v in QUESTIONS]}", "'questions': [{'id': k, 'text': v} for k,v in QUESTIONS], 'demographics': DEMO_QUESTIONS}")
    src = replace_once(src, "class Submission(BaseModel):\n    answers: dict[str, StrictInt]\n    manipulation: Literal['yes','no','unsure']", "class Submission(BaseModel):\n    answers: dict[str, StrictInt]\n    manipulation: Literal['yes','no','unsure']\n    demographics: dict[str, str]")
    src = replace_once(src, "        raise HTTPException(400, 'Please answer all questions (1–7).')\n    with db() as c:", "        raise HTTPException(400, 'Please answer all questions (1–7).')\n    if set(body.demographics) != set(DEMO_KEYS) or any(body.demographics[k] not in DEMO_ALLOWED[k] for k in DEMO_KEYS):\n        raise HTTPException(400, 'Invalid demographic responses.')\n    with db() as c:")
    src = replace_once(src, "            c.execute('UPDATE participants SET submitted_at=%s, manipulation=%s WHERE id=%s',", "            c.execute('INSERT INTO demographics (participant_id,age_group,gender,education,occupation,ad_frequency,ai_familiarity) VALUES (%s,%s,%s,%s,%s,%s,%s)',\n                      (p['id'], *[body.demographics[k] for k in DEMO_KEYS]))\n            c.execute('UPDATE participants SET submitted_at=%s, manipulation=%s WHERE id=%s',")
    src = replace_once(src, "*fields[2:],*KEYS])", "*fields[2:],*KEYS,*DEMO_KEYS])")
    src = replace_once(src, "        for p in c.execute('SELECT * FROM participants ORDER BY consent_at,id'):", "        demos = {r['participant_id']: r for r in c.execute('SELECT * FROM demographics')}\n        for p in c.execute('SELECT * FROM participants ORDER BY consent_at,id'):")
    src = replace_once(src, "*[scores.get(k,'') for k in KEYS]])", "*[scores.get(k,'') for k in KEYS],\n                             *[demos.get(p['id'],{}).get(k,'') for k in DEMO_KEYS]])")
    src = replace_once(src, "        answers = c.execute('SELECT participant_id,item,score FROM answers')", "        answers = c.execute('SELECT participant_id,item,score FROM answers')\n        demos = {r['participant_id']: r for r in c.execute('SELECT * FROM demographics')}")
    src = replace_once(src, "construct(p,'AS'),construct(p,'BA')]", "construct(p,'AS'),construct(p,'BA'),\n                 *[demos.get(p['id'],{}).get(k) for k in DEMO_KEYS]]")
    src = replace_once(src, "*KEYS,'AS mean*','BA mean*']", "*KEYS,'AS mean*','BA mean*',*DEMO_KEYS]")
    src = replace_once(src, 'RESEARCH ADMIN · V1.1', 'RESEARCH ADMIN · V1.3')
    src = replace_once(src, 'Dữ liệu phát video do trình duyệt báo cáo', 'Các cột nhân khẩu học dùng mã lựa chọn; prefer_not = không muốn trả lời; trống = dữ liệu trước V1.3 hoặc chưa gửi. Dữ liệu phát video do trình duyệt báo cáo')
    src = replace_once(src, "            c.execute('SELECT participant_id FROM answers LIMIT 1')", "            c.execute('SELECT participant_id FROM answers LIMIT 1')\n            c.execute('SELECT participant_id FROM demographics LIMIT 1')")
    return src

JS_MARKER = '// V1.3: demographic questions'

def patch_js(src):
    if JS_MARKER in src:
        return src
    src = replace_once(src, 'Hệ thống lưu câu trả lời, thời điểm và tiến trình phát video, không yêu cầu tên hay email.', 'Hệ thống lưu câu trả lời, thông tin nhân khẩu học tùy chọn, thời điểm và tiến trình phát video; không yêu cầu tên hay email.')
    anchor = '    form.onsubmit=async e=>'
    section = '''    // V1.3: demographic questions
    const heading=document.createElement('h2');heading.textContent='Thông tin chung';
    const hint=document.createElement('p');hint.className='muted';hint.textContent='Bạn có thể chọn “Không muốn trả lời” ở bất kỳ câu hỏi nào.';
    const submitButton=form.querySelector('button[type="submit"]');
    form.insertBefore(heading,submitButton);form.insertBefore(hint,submitButton);
    for(const q of s.demographics){
      const field=document.createElement('fieldset'),legend=document.createElement('legend');
      legend.textContent=q.text;field.append(legend);
      const select=document.createElement('select');select.className='demographic-select';select.name='demo_'+q.id;select.required=true;select.setAttribute('aria-label',q.text);
      const placeholder=new Option('Chọn câu trả lời','',true,true);placeholder.disabled=true;select.append(placeholder);
      for(const o of q.options)select.append(new Option(o.label,o.value));
      field.append(select);form.insertBefore(field,submitButton);
    }
'''
    src = replace_once(src, anchor, section+anchor)
    src = replace_once(src, "try{render(await api('submit',{answers,manipulation:data.get('manipulation')}));}", "const demographics={};for(const q of s.demographics)demographics[q.id]=data.get('demo_'+q.id);try{render(await api('submit',{answers,manipulation:data.get('manipulation'),demographics}));}")
    return src


def prepare(root):
    files = ['app.py','static/survey.js','static/index.html','static/style.css','database.sql','.gitignore']
    original = {f:(root/f).read_text(encoding='utf-8') for f in files}
    updated = original.copy()
    updated['app.py'] = patch_app(original['app.py'])
    compile(updated['app.py'],str(root/'app.py'),'exec')
    updated['static/survey.js'] = patch_js(original['static/survey.js'])
    for old,new in [('/static/survey.js"','/static/survey.js?v=1.3"'),('/static/style.css"','/static/style.css?v=1.3"')]:
        if new not in updated['static/index.html']:
            updated['static/index.html'] = replace_once(updated['static/index.html'],old,new)
    if '.demographic-select{' not in updated['static/style.css']:
        updated['static/style.css'] += '\n.demographic-select{display:block;width:100%;margin-top:12px;padding:12px;border:1px solid #b8c7d0;border-radius:8px;background:white;color:#183047;font:inherit;min-height:48px}.demographic-select:focus-visible{outline:3px solid #1b6fc2;outline-offset:2px}\n'
    schema = updated['database.sql']
    if 'CREATE TABLE IF NOT EXISTS randomization_state' not in schema:
        schema += '\n'+BLOCK_DDL+'\n'
    if 'CREATE TABLE IF NOT EXISTS demographics' not in schema:
        schema += '\n'+DDL+';\n'
    updated['database.sql'] = schema
    for rule in ('*.bak','.v13-backup-*/'):
        if rule not in updated['.gitignore'].splitlines():
            updated['.gitignore'] += '\n'+rule+'\n'
    return original, updated


def atomic_write(path, value):
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
        f.write(value)
        tmp=Path(f.name)
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    root=Path.cwd()
    if not (root/'.env').is_file() or not (root/'app.py').is_file():
        sys.exit('Open the ai_survey_mysql folder in Terminal first.')
    try:
        original,updated=prepare(root)
    except (ValueError,OSError,SyntaxError) as exc:
        sys.exit(f'No files changed: {exc}')
    from dotenv import load_dotenv
    import mysql.connector
    load_dotenv(root/'.env')
    conn=mysql.connector.connect(host=os.getenv('DB_HOST','127.0.0.1'),port=int(os.getenv('DB_PORT','3306')),
        user=os.getenv('DB_USER','root'),password=os.getenv('DB_PASSWORD',''),database=os.getenv('DB_NAME','ai_survey_db'),charset='utf8mb4',autocommit=False,connection_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT id FROM randomization_state WHERE id=1'); row=cur.fetchone()
            if not row: raise RuntimeError('V1.2 allocation state missing; no source files changed.')
            cur.execute(DDL)
            cur.execute('SELECT participant_id, '+','.join(KEYS)+' FROM demographics LIMIT 1');cur.fetchall()
        conn.commit()
    finally:
        conn.close()
    changed=[f for f in original if original[f]!=updated[f]]
    if changed:
        backup=Path(tempfile.mkdtemp(prefix='.v13-backup-',dir=root))
        for f in changed:
            p=backup/f;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(original[f],encoding='utf-8')
        written=[]
        try:
            for f in changed:
                atomic_write(root/f,updated[f]);written.append(f)
        except BaseException:
            for f in written: atomic_write(root/f,original[f])
            raise
        print('Backup:',backup.name)
    print('V1.3 installed: demographic questions, MySQL storage, Admin and CSV.')
    print('Existing participants, answers and allocation queue preserved.')
    print('Restart: python app.py')

if __name__=='__main__':
    main()
