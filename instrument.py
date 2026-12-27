import hashlib,json,re,random
from pathlib import Path
from settings import ROOT
STAGES=('b_age','b_rest','c','video','d1','ba','ads','f','g','h')
PRODUCTS=('nord','lx','netviet')
CELLS=tuple(p+'_'+g for p in PRODUCTS for g in 'AB')
def canonical(o):return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def file_hash(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for data in iter(lambda:f.read(1024*1024),b''):h.update(data)
    return h.hexdigest()
def all_questions(c):
    return [c['consent_question']]+[q for s in STAGES if s!='video' for q in c['groups'][s]]
def load_config(phase='demo',root=ROOT):
    c=json.loads((root/'questionnaire.json').read_text())
    if c['version']!='4.0':raise ValueError('Invalid version')
    if phase=='official' and (c.get('official_ready') is not True or not str(c.get('research_contact','')).strip()):raise ValueError('Official requires approved stimulus and research contact')
    if not 0<float(c['video_duration'])<=7200:raise ValueError('Invalid duration')
    if set(c['stimuli'])!=set(PRODUCTS):raise ValueError('Missing stimuli')
    seen=set()
    for p,v in c['stimuli'].items():
        if set(v['files'])!={'A','B'} or not v['brand'].strip():raise ValueError('Invalid stimuli')
        for f in v['files'].values():
            if not re.fullmatch('[0-9a-f]{64}\\.mp4',f) or f in seen:raise ValueError('Invalid or duplicate stimulus')
            path=root/'assets'/f
            if not path.is_file() or file_hash(path)!=path.stem:raise ValueError('Missing/modified stimulus: '+f)
            seen.add(f)
    ids=[q['id'] for q in all_questions(c)]
    if len(ids)!=len(set(ids)) or len(ids)!=39:raise ValueError('Expected 39 distinct questionnaire items')
    if [q['id'] for q in c['groups']['f']]!=['BR1','MC1','MC2']:raise ValueError('Check brand recall order')
    return hashlib.sha256(canonical(c).encode()).hexdigest(),c
def display_questions(cfg,stage,pid):
    qs=json.loads(canonical(cfg['groups'][stage]))
    for q in qs:
        n=q.get('shuffle_first',0)
        if n:
            prefix=q['options'][:n];random.Random(hashlib.sha256((pid+'|'+q['id']).encode()).digest()).shuffle(prefix)
            q['options']=prefix+q['options'][n:]
    return qs
