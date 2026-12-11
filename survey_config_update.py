"""V1.6 installer. Run in the existing V1.5 project with the server stopped."""
import ast
import json
import os
import sys
import tempfile
from pathlib import Path

# Embedded companion module is installed automatically.
RUNTIME = '"""V1.6 configuration validation and immutable stimulus snapshots."""\nimport hashlib\nimport json\nimport re\nimport shutil\nimport tempfile\nfrom pathlib import Path\n\nTEXT_DEFAULTS = {\n    \'title\': \'Khảo sát trải nghiệm quảng cáo\',\n    \'introduction\': \'Khảo sát này tìm hiểu cảm nhận của người xem đối với quảng cáo video.\',\n    \'ai_label\': \'Quảng cáo được tạo bằng AI\',\n    \'debriefing\': \'Thiết kế thử nghiệm phân người tham gia ngẫu nhiên vào hai điều kiện: cùng một video có hoặc không có nhãn công khai AI.\',\n}\nDDL = \'\'\'CREATE TABLE IF NOT EXISTS survey_configurations (\n    revision VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,\n    config_json LONGTEXT NOT NULL,\n    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4\'\'\'\nCOLUMN = "config_revision VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT \'legacy-v15\'"\n\n\ndef default_config(questions):\n    return {**TEXT_DEFAULTS, \'video_file\': \'static/advertisement.mp4\', \'official_ready\': False,\n            \'questions\': [{\'id\': k, \'text\': v} for k,v in questions]}\n\n\ndef canonical(value):\n    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(\',\', \':\'))\n\n\ndef validate(cfg):\n    expected = set(TEXT_DEFAULTS) | {\'video_file\',\'official_ready\',\'questions\'}\n    if not isinstance(cfg, dict) or set(cfg) != expected:\n        raise ValueError(\'survey_config.json: missing or unknown fields; keep the original field names.\')\n    for key in TEXT_DEFAULTS:\n        limit = 120 if key in (\'title\',\'ai_label\') else 3000\n        if not isinstance(cfg[key], str) or not cfg[key].strip() or len(cfg[key]) > limit:\n            raise ValueError(f\'Invalid {key}: use 1–{limit} characters.\')\n    if type(cfg[\'official_ready\']) is not bool:\n        raise ValueError(\'official_ready must be true or false.\')\n    if not isinstance(cfg[\'video_file\'], str) or not cfg[\'video_file\']:\n        raise ValueError(\'video_file must be a relative MP4 path.\')\n    qs = cfg[\'questions\']\n    if not isinstance(qs,list) or not 2 <= len(qs) <= 60:\n        raise ValueError(\'Use 2–60 questions, including at least one AS and one BA item.\')\n    ids = set()\n    for q in qs:\n        if not isinstance(q,dict) or set(q) != {\'id\',\'text\'} or not isinstance(q[\'id\'],str) or not re.fullmatch(r\'(AS|BA)[1-9][0-9]?\', q[\'id\']) or q[\'id\'] in ids:\n            raise ValueError(\'Each question needs a unique AS1…AS99 or BA1…BA99 id.\')\n        if not isinstance(q[\'text\'],str) or not q[\'text\'].strip() or len(q[\'text\']) > 1000:\n            raise ValueError(\'Question text must contain 1–1000 characters.\')\n        ids.add(q[\'id\'])\n    if not all(any(k.startswith(prefix) for k in ids) for prefix in (\'AS\',\'BA\')):\n        raise ValueError(\'Both AS and BA questions are required.\')\n    return cfg\n\n\ndef file_hash(path):\n    h = hashlib.sha256()\n    with path.open(\'rb\') as f:\n        for chunk in iter(lambda: f.read(1024*1024), b\'\'):\n            h.update(chunk)\n    return h.hexdigest()\n\n\ndef snapshot(root, cfg):\n    validate(cfg)\n    raw = Path(cfg[\'video_file\'])\n    video = (root/raw).resolve()\n    if raw.is_absolute() or not video.is_relative_to(root.resolve()) or video.suffix.lower() != \'.mp4\' or not video.is_file() or not video.stat().st_size:\n        raise ValueError(\'video_file must point to an existing non-empty MP4 inside this project.\')\n    digest = file_hash(video)\n    archive = root/\'static\'/\'stimuli\'\n    archive.mkdir(exist_ok=True)\n    dest = archive/(digest+\'.mp4\')\n    if dest.exists():\n        if file_hash(dest) != digest:\n            raise ValueError(\'Archived video damaged; restore it before continuing.\')\n    else:\n        with tempfile.NamedTemporaryFile(dir=archive,delete=False) as f:\n            tmp = Path(f.name)\n        try:\n            shutil.copyfile(video,tmp)\n            if file_hash(tmp) != digest:\n                raise ValueError(\'Video changed while copying; retry with server stopped.\')\n            tmp.chmod(0o644)\n            tmp.replace(dest)\n        finally:\n            tmp.unlink(missing_ok=True)\n    result = {k:v for k,v in cfg.items() if k not in (\'video_file\',\'official_ready\')}\n    result.update(video_sha256=digest, video_url=\'/static/stimuli/\'+dest.name)\n    return result\n\n\ndef revision_of(cfg):\n    return hashlib.sha256(canonical(cfg).encode(\'utf-8\')).hexdigest()\n\n\ndef initialize(root, db, phase, questions, *, export_only=False):\n    # All old sessions remain on the original configuration. Old pre-V1.6\n    # records are labelled legacy, not proof of an exact historical stimulus.\n    registry = {}\n    with db() as c:\n        for row in c.execute(\'SELECT revision,config_json FROM survey_configurations\'):\n            registry[row[\'revision\']] = json.loads(row[\'config_json\'])\n        if \'legacy-v15\' not in registry:\n            legacy = snapshot(root,default_config(questions))\n            c.execute(\'INSERT INTO survey_configurations (revision,config_json) VALUES (%s,%s)\', (\'legacy-v15\',canonical(legacy)))\n            registry[\'legacy-v15\'] = legacy\n        if export_only:\n            return None, registry\n        cfg = validate(json.loads((root/\'survey_config.json\').read_text(encoding=\'utf-8\')))\n        if phase == \'official\' and not cfg[\'official_ready\']:\n            raise ValueError(\'Official blocked: finish ethics/materials review and set official_ready to true first.\')\n        active = snapshot(root,cfg)\n        revision = revision_of(active)\n        if phase != \'demo\':\n            used = c.execute(\'SELECT DISTINCT config_revision FROM participants WHERE study_phase=%s\', (phase,))\n            if any(row[\'config_revision\'] != revision for row in used):\n                raise ValueError(\'Configuration frozen for \'+phase+\': restore the original config and video. Do not mix instruments within this phase.\')\n        if revision not in registry:\n            c.execute(\'INSERT INTO survey_configurations (revision,config_json) VALUES (%s,%s)\', (revision,canonical(active)))\n            registry[revision] = active\n        used = {row[\'config_revision\'] for row in c.execute(\'SELECT DISTINCT config_revision FROM participants\')}\n        for rev in used:\n            if rev not in registry:\n                raise ValueError(\'Missing configuration snapshot: \'+rev)\n            f = root/\'static\'/\'stimuli\'/(registry[rev][\'video_sha256\']+\'.mp4\')\n            if not f.is_file() or file_hash(f) != registry[rev][\'video_sha256\']:\n                raise ValueError(\'Missing or modified archived video for \'+rev+\'; restore the stimuli directory.\')\n    return revision,registry\n'
MARKER = '# V1.6: versioned survey configuration'


def once(src, old, new):
    if src.count(old) != 1:
        raise ValueError('Unexpected source anchor: '+old[:100])
    return src.replace(old,new,1)


HELPERS = '''# V1.6: versioned survey configuration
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

'''


def patch_app(s):
    if MARKER in s:
        return s
    if '# V1.5: research phases and quality review' not in s:
        raise ValueError('Install V1.5 first.')
    s = once(s, 'def state(p):\n', HELPERS+'def state(p):\n')
    old = """    if p is None:
        return {'step': 'consent'}
    if p['submitted_at']:
        return {'step': 'done'}
    if p['video_at']:
        return {'step': 'questions', 'questions': [{'id': k, 'text': v} for k,v in QUESTIONS], 'demographics': DEMO_QUESTIONS}
    return {'step': 'video', 'disclosure': p['condition'] == 'A'}"""
    new = """    cfg = config_for(p)
    if p is None:
        return {'step':'consent', 'title':cfg['title'], 'introduction':cfg['introduction'], 'demo':STUDY_PHASE=='demo'}
    if p['submitted_at']:
        return done_state(p)
    if p['video_at']:
        return {'step':'questions', 'title':cfg['title'], 'questions':cfg['questions'], 'demographics':DEMO_QUESTIONS}
    result = {'step':'video', 'title':cfg['title'], 'video_url':cfg['video_url'], 'disclosure':p['condition']=='A'}
    if p['condition']=='A':
        result['ai_label'] = cfg['ai_label']
    return result"""
    s = once(s,old,new)
    s = once(s,'consent_at,study_phase) VALUES (%s,%s,%s,%s,%s)', 'consent_at,study_phase,config_revision) VALUES (%s,%s,%s,%s,%s,%s)')
    s = once(s,'allocate_condition(c), now(), STUDY_PHASE))','allocate_condition(c), now(), STUDY_PHASE, ACTIVE_REVISION))')
    s = once(s,"    if set(body.answers) != set(KEYS) or any(not 1 <= x <= 7 for x in body.answers.values()):\n        raise HTTPException(400, 'Please answer all questions (1–7).')\n",'')
    s = once(s,"        if not p['submitted_at']:\n            c.executemany", "        if not p['submitted_at']:\n            keys = question_keys(p)\n            if set(body.answers) != set(keys) or any(not 1 <= x <= 7 for x in body.answers.values()):\n                raise HTTPException(400, 'Please answer all questions (1–7).')\n            c.executemany")
    s = once(s,"[(p['id'], k, body.answers[k]) for k in KEYS]", "[(p['id'], k, body.answers[k]) for k in keys]")
    s = once(s,"    return {'step':'done'}", "    return done_state(p)")
    s = once(s,"    return {'step': 'consent'}", "    return state(None)")
    s = once(s,'    valid = bool(KEYS) and all(k in scores and isinstance(scores[k], int) and 1 <= scores[k] <= 7 for k in KEYS)', '    keys = question_keys(p)\n    valid = bool(keys) and all(k in scores and isinstance(scores[k], int) and 1 <= scores[k] <= 7 for k in keys)')
    s = once(s,'len(KEYS) > 1 and len({scores[k] for k in KEYS})','len(keys) > 1 and len({scores[k] for k in keys})')
    s = once(s,"'study_phase','elapsed_seconds','quality_flags'])","'study_phase','elapsed_seconds','quality_flags','config_revision'])")
    s = once(s,"';'.join(quality_flags(p,scores,demos.get(p['id'],{})))])","';'.join(quality_flags(p,scores,demos.get(p['id'],{}))),p['config_revision']])")
    s = once(s,'manipulation, study_phase FROM participants','manipulation, study_phase, config_revision FROM participants')
    s = once(s,'keys = [k for k in KEYS if k.startswith(prefix)]','keys = [k for k in question_keys(p) if k.startswith(prefix)]')
    s = once(s,"cells = [p['id'],p['study_phase'],p['condition']", "cells = [p['id'],p['study_phase'],p['config_revision'],p['condition']")
    s = once(s,"headers = ['Respondent ID','Giai đoạn','Nhóm'", "headers = ['Respondent ID','Giai đoạn','Phiên bản','Nhóm'")
    s = once(s,'RESEARCH ADMIN · V1.5','RESEARCH ADMIN · V1.6')
    s = once(s,'    quality_rows =', '''    html += f'<section><h2>Cấu hình khảo sát</h2><p>Phiên bản đang nhận lượt mới: <code>{esc(ACTIVE_REVISION)}</code></p><p>{esc(config_for()["title"])} · {len(config_for()["questions"])} câu Likert</p><nav class="actions"><a class="btn" href="/admin/codebook">Tải cấu hình các phiên bản (JSON)</a></nav><p class="note">Chỉnh survey_config.json khi server dừng. Không gộp điểm giữa các phiên bản nếu nội dung khác nhau. Dữ liệu legacy-v15 là dữ liệu cũ, không xác minh được chính xác video lịch sử.</p></section>'
    quality_rows =''')
    s = once(s,"@app.get('/admin', dependencies=[Depends(require_admin)])", '''@app.get('/admin/codebook', dependencies=[Depends(require_admin)])
def admin_codebook():
    import json
    return Response(json.dumps(CONFIGS,ensure_ascii=False,indent=2), media_type='application/json', headers={'Content-Disposition':'attachment; filename=survey_codebook.json'})

@app.get('/admin', dependencies=[Depends(require_admin)])''')
    s = once(s,"    if len(sys.argv)>1 and sys.argv[1]=='export':\n", "    if len(sys.argv)>1 and sys.argv[1]=='export':\n        init_config(export_only=True)\n")
    return s


def patch_js(s):
    if '// V1.6: configuration text' in s:
        return s
    s = once(s,'  clearError();stage(s.step);', '''  clearError();stage(s.step);
  // V1.6: configuration text; use textContent, never insert user-configured HTML.
  document.title=s.title;
  document.querySelector('header small').textContent=s.title;''')
    s = once(s,'    const agree=document.querySelector', '''    content.querySelector('h1 + p').textContent=s.introduction;
    if(!s.demo)content.querySelector('.notice').remove();
    const agree=document.querySelector''')
    s = once(s,'<source src="/static/advertisement.mp4" type="video/mp4">','<source type="video/mp4">')
    s = once(s,"'<span class=\"disclosure\">Quảng cáo được tạo bằng AI</span>'", "'<span class=\"disclosure\"></span>'")
    s = once(s,"    // Use the browser's union", '''    v.querySelector('source').src=s.video_url;v.load();
    if(s.disclosure)content.querySelector('.disclosure').textContent=s.ai_label;
    // Use the browser's union''')
    s = once(s,"  }\n  window.scrollTo", '''    content.querySelector('.notice p').textContent=s.debriefing+(s.demo?' Bản hiện tại chỉ dùng để kiểm thử hệ thống.':'');
  }
  window.scrollTo''')
    return s


def prepare(root):
    names = ['app.py','static/survey.js','static/index.html','database.sql','.gitignore']
    old = {n:(root/n).read_text(encoding='utf-8') for n in names}
    new = old.copy()
    new['app.py'] = patch_app(old['app.py'])
    new['static/survey.js'] = patch_js(old['static/survey.js'])
    new['static/index.html'] = old['static/index.html'].replace('/static/survey.js?v=1.4"','/static/survey.js?v=1.6"')
    namespace = {};exec(compile(RUNTIME,'survey_config_runtime.py','exec'),namespace)
    questions = next(ast.literal_eval(n.value) for n in ast.parse(old['app.py']).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='QUESTIONS' for t in n.targets))
    runtime_path = root/'survey_config_runtime.py'
    config_path = root/'survey_config.json'
    for p in (runtime_path,config_path):
        if p.exists():old[p.name]=p.read_text(encoding='utf-8')
    new[runtime_path.name]=RUNTIME
    new[config_path.name]=old.get(config_path.name,json.dumps(namespace['default_config'](questions),ensure_ascii=False,indent=2)+'\n')
    namespace['validate'](json.loads(new[config_path.name]))
    if 'config_revision VARCHAR' not in new['database.sql']:
        new['database.sql']=once(new['database.sql'],"study_phase ENUM('demo','pilot','official') NOT NULL DEFAULT 'demo'", "study_phase ENUM('demo','pilot','official') NOT NULL DEFAULT 'demo',\n    "+namespace['COLUMN'])
    if 'CREATE TABLE IF NOT EXISTS survey_configurations' not in new['database.sql']:
        new['database.sql']+='\n'+namespace['DDL']+';\n'
    if '.v16-backup-*/' not in new['.gitignore'].splitlines():new['.gitignore']+='\n.v16-backup-*/\n'
    compile(new['app.py'],'app.py','exec')
    return old,new,namespace


def atomic(path, value):
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False) as f:
        f.write(value);tmp=Path(f.name)
    try:os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)


def migrate(root, runtime):
    import mysql.connector
    from dotenv import load_dotenv
    load_dotenv(root/'.env')
    conn=mysql.connector.connect(host=os.getenv('DB_HOST','127.0.0.1'),port=int(os.getenv('DB_PORT','3306')),user=os.getenv('DB_USER','root'),password=os.getenv('DB_PASSWORD',''),database=os.getenv('DB_NAME','ai_survey_db'),charset='utf8mb4',autocommit=False,connection_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT study_phase FROM participants LIMIT 1');cur.fetchall()
            cur.execute(runtime['DDL'])
            cur.execute("SELECT COLUMN_TYPE,IS_NULLABLE,CHARACTER_SET_NAME,COLLATION_NAME,COLUMN_DEFAULT FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='participants' AND COLUMN_NAME='config_revision'")
            row=cur.fetchone()
            if row is None:cur.execute('ALTER TABLE participants ADD COLUMN '+runtime['COLUMN'])
            elif tuple(row)!=('varchar(64)','NO','ascii','ascii_bin','legacy-v15'):raise ValueError('Existing config_revision is incompatible; no data overwritten.')
        conn.commit()
    finally:conn.close()


def main():
    root=Path.cwd()
    if not (root/'.env').is_file():sys.exit('Open ai_survey_mysql first.')
    try:old,new,runtime=prepare(root)
    except (ValueError,OSError,SyntaxError) as e:sys.exit('No source files changed: '+str(e))
    migrate(root,runtime)
    changed=[n for n in new if old.get(n)!=new[n]]
    if changed:
        backup=Path(tempfile.mkdtemp(prefix='.v16-backup-',dir=root))
        for n in changed:
            if n in old:
                p=backup/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(old[n],encoding='utf-8')
        written=[]
        try:
            for n in changed:atomic(root/n,new[n]);written.append(n)
        except BaseException:
            for n in written:
                if n in old:atomic(root/n,old[n])
                else:(root/n).unlink(missing_ok=True)
            raise
        print('Backup:',backup.name)
    print('V1.6 installed. Edit survey_config.json with server stopped.')
    print('Existing responses and allocation queues preserved; legacy rows labelled legacy-v15.')
    print('Restart: python app.py')

if __name__=='__main__':main()
