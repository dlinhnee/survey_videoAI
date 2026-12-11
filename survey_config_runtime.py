"""V1.6 configuration validation and immutable stimulus snapshots."""
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path

TEXT_DEFAULTS = {
    'title': 'Khảo sát trải nghiệm quảng cáo',
    'introduction': 'Khảo sát này tìm hiểu cảm nhận của người xem đối với quảng cáo video.',
    'ai_label': 'Quảng cáo được tạo bằng AI',
    'debriefing': 'Thiết kế thử nghiệm phân người tham gia ngẫu nhiên vào hai điều kiện: cùng một video có hoặc không có nhãn công khai AI.',
}
DDL = '''CREATE TABLE IF NOT EXISTS survey_configurations (
    revision VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    config_json LONGTEXT NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4'''
COLUMN = "config_revision VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT 'legacy-v15'"


def default_config(questions):
    return {**TEXT_DEFAULTS, 'video_file': 'static/advertisement.mp4', 'official_ready': False,
            'questions': [{'id': k, 'text': v} for k,v in questions]}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def validate(cfg):
    expected = set(TEXT_DEFAULTS) | {'video_file','official_ready','questions'}
    if not isinstance(cfg, dict) or set(cfg) != expected:
        raise ValueError('survey_config.json: missing or unknown fields; keep the original field names.')
    for key in TEXT_DEFAULTS:
        limit = 120 if key in ('title','ai_label') else 3000
        if not isinstance(cfg[key], str) or not cfg[key].strip() or len(cfg[key]) > limit:
            raise ValueError(f'Invalid {key}: use 1–{limit} characters.')
    if type(cfg['official_ready']) is not bool:
        raise ValueError('official_ready must be true or false.')
    if not isinstance(cfg['video_file'], str) or not cfg['video_file']:
        raise ValueError('video_file must be a relative MP4 path.')
    qs = cfg['questions']
    if not isinstance(qs,list) or not 2 <= len(qs) <= 60:
        raise ValueError('Use 2–60 questions, including at least one AS and one BA item.')
    ids = set()
    for q in qs:
        if not isinstance(q,dict) or set(q) != {'id','text'} or not isinstance(q['id'],str) or not re.fullmatch(r'(AS|BA)[1-9][0-9]?', q['id']) or q['id'] in ids:
            raise ValueError('Each question needs a unique AS1…AS99 or BA1…BA99 id.')
        if not isinstance(q['text'],str) or not q['text'].strip() or len(q['text']) > 1000:
            raise ValueError('Question text must contain 1–1000 characters.')
        ids.add(q['id'])
    if not all(any(k.startswith(prefix) for k in ids) for prefix in ('AS','BA')):
        raise ValueError('Both AS and BA questions are required.')
    return cfg


def file_hash(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def snapshot(root, cfg):
    validate(cfg)
    raw = Path(cfg['video_file'])
    video = (root/raw).resolve()
    if raw.is_absolute() or not video.is_relative_to(root.resolve()) or video.suffix.lower() != '.mp4' or not video.is_file() or not video.stat().st_size:
        raise ValueError('video_file must point to an existing non-empty MP4 inside this project.')
    digest = file_hash(video)
    archive = root/'static'/'stimuli'
    archive.mkdir(exist_ok=True)
    dest = archive/(digest+'.mp4')
    if dest.exists():
        if file_hash(dest) != digest:
            raise ValueError('Archived video damaged; restore it before continuing.')
    else:
        with tempfile.NamedTemporaryFile(dir=archive,delete=False) as f:
            tmp = Path(f.name)
        try:
            shutil.copyfile(video,tmp)
            if file_hash(tmp) != digest:
                raise ValueError('Video changed while copying; retry with server stopped.')
            tmp.chmod(0o644)
            tmp.replace(dest)
        finally:
            tmp.unlink(missing_ok=True)
    result = {k:v for k,v in cfg.items() if k not in ('video_file','official_ready')}
    result.update(video_sha256=digest, video_url='/static/stimuli/'+dest.name)
    return result


def revision_of(cfg):
    return hashlib.sha256(canonical(cfg).encode('utf-8')).hexdigest()


def initialize(root, db, phase, questions, *, export_only=False):
    # All old sessions remain on the original configuration. Old pre-V1.6
    # records are labelled legacy, not proof of an exact historical stimulus.
    registry = {}
    with db() as c:
        for row in c.execute('SELECT revision,config_json FROM survey_configurations'):
            registry[row['revision']] = json.loads(row['config_json'])
        if 'legacy-v15' not in registry:
            legacy = snapshot(root,default_config(questions))
            c.execute('INSERT INTO survey_configurations (revision,config_json) VALUES (%s,%s)', ('legacy-v15',canonical(legacy)))
            registry['legacy-v15'] = legacy
        if export_only:
            return None, registry
        cfg = validate(json.loads((root/'survey_config.json').read_text(encoding='utf-8')))
        if phase == 'official' and not cfg['official_ready']:
            raise ValueError('Official blocked: finish ethics/materials review and set official_ready to true first.')
        active = snapshot(root,cfg)
        revision = revision_of(active)
        if phase != 'demo':
            used = c.execute('SELECT DISTINCT config_revision FROM participants WHERE study_phase=%s', (phase,))
            if any(row['config_revision'] != revision for row in used):
                raise ValueError('Configuration frozen for '+phase+': restore the original config and video. Do not mix instruments within this phase.')
        if revision not in registry:
            c.execute('INSERT INTO survey_configurations (revision,config_json) VALUES (%s,%s)', (revision,canonical(active)))
            registry[revision] = active
        used = {row['config_revision'] for row in c.execute('SELECT DISTINCT config_revision FROM participants')}
        for rev in used:
            if rev not in registry:
                raise ValueError('Missing configuration snapshot: '+rev)
            f = root/'static'/'stimuli'/(registry[rev]['video_sha256']+'.mp4')
            if not f.is_file() or file_hash(f) != registry[rev]['video_sha256']:
                raise ValueError('Missing or modified archived video for '+rev+'; restore the stimuli directory.')
    return revision,registry
