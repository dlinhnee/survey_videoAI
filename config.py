import json, hashlib, re
from pathlib import Path
ROOT=Path(__file__).resolve().parent
PHASES=('demo','pilot','official')
DEMO_QUESTIONS=json.loads((ROOT/'demographics.json').read_text())
PRE_QUESTIONS=[q for q in DEMO_QUESTIONS if q['id']!='ai_familiarity']
DEMO_ALLOWED={q['id']:{o['value'] for o in q['options']} for q in DEMO_QUESTIONS}

def canonical(obj): return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',',':'))
def file_hash(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def load_config(phase):
    if phase not in PHASES: raise ValueError('Invalid phase')
    cfg=json.loads((ROOT/'survey_config.json').read_text())
    for k in ('title','introduction','ai_label','debriefing','consent_text','privacy_notice'):
        if not isinstance(cfg.get(k),str) or not cfg[k].strip(): raise ValueError('Missing config text')
    if phase=='official' and (cfg.get('official_ready') is not True or not str(cfg.get('research_contact','')).strip()):
        raise ValueError('Official requires approved materials and research contact')
    p=(ROOT/cfg['video_file']).resolve(); assets=(ROOT/'video_component/assets').resolve()
    if p.parent!=assets or p.suffix!='.mp4' or not p.is_file() or p.stem!=file_hash(p):raise ValueError('Video must be a hash-named MP4 in video_component/assets')
    if not 0<float(cfg['video_duration'])<=7200: raise ValueError('Invalid duration')
    qs=cfg['questions']; ids=[q['id'] for q in qs]
    if not 2<=len(qs)<=60 or len(set(ids))!=len(ids) or not all(re.fullmatch(r'(AS|BA)[1-9][0-9]?',k) for k in ids) or not all(any(k.startswith(x) for k in ids) for x in ('AS','BA')) or not all(isinstance(q['text'],str) and q['text'].strip() for q in qs):raise ValueError('Invalid questions')
    cfg['video_sha256']=p.stem; cfg['video_url']='assets/'+p.name
    cfg['demographic_questions']=DEMO_QUESTIONS
    cfg['allocation_protocol']='block-4-6-8-quota-lease30-v3'
    cfg['ui_protocol']='consent-profile-video-outcomes-manipulation-ai-familiarity-v3'
    return hashlib.sha256(canonical(cfg).encode()).hexdigest(),cfg
