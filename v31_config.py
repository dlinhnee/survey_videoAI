"""Frozen, validated instrument definition. No secrets are stored here."""
import json,hashlib,re,random
from pathlib import Path
ROOT=Path(__file__).resolve().parent
PHASES=('demo','pilot','official')
STAGES=('b_age','b_rest','c','video','d1','ba','ads','f','g','h')
def canonical(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def file_hash(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def all_questions(cfg):
    return [cfg['consent_question']]+[q for stage in STAGES if stage!='video' for q in cfg['groups'][stage]]
def load_config(phase,root=ROOT):
    if phase not in PHASES:raise ValueError('Unknown phase')
    cfg=json.loads((root/'questionnaire_v31.json').read_text())
    if cfg.get('version')!='3.1':raise ValueError('Invalid version')
    if phase=='official' and (cfg.get('official_ready') is not True or not str(cfg.get('research_contact','')).strip()):
        raise ValueError('Official requires approved stimulus and research contact')
    if not 0<float(cfg['video_duration'])<=7200:raise ValueError('Invalid duration')
    if set(cfg['video_files'])!={'A','B'}:raise ValueError('Missing video condition')
    urls={}
    for g,f in cfg['video_files'].items():
        p=(root/f).resolve()
        if p.parent!=(root/'video_component/assets').resolve() or p.suffix!='.mp4' or not p.is_file() or p.stem!=file_hash(p):raise ValueError('Invalid hash-named video')
        urls[g]='assets/'+p.name
    if urls['A']==urls['B']:raise ValueError('Two different video files required')
    cfg['video_urls']=urls
    qs=all_questions(cfg);ids=[q['id'] for q in qs]
    expected_count=39 if 'ATT1' in ids else 38
    if len(ids)!=expected_count or len(set(ids))!=len(ids):raise ValueError('Invalid questionnaire')
    for q in qs:
        if not re.fullmatch(r'[A-Z][A-Z0-9_]{0,31}',q['id']) or not q['text'].strip():raise ValueError('Invalid item')
        if q['type']=='scale':
            if q['min']!=1 or q['max'] not in (5,7,10):raise ValueError('Invalid scale')
        elif q['type']=='choice':
            values=[o['value'] for o in q['options']]
            if len(set(values))!=len(values) or not values:raise ValueError('Invalid options')
        else:raise ValueError('Invalid type')
    cfg['allocation_protocol']='block-4-6-8-quota-lease30-v31'
    cfg['ui_protocol']='screen-gs-video-ba-ads-check-demo-ai-v31'
    return hashlib.sha256(canonical(cfg).encode()).hexdigest(),cfg
def display_questions(cfg,stage,pid):
    # Stable order per participant, retained after refresh. No correctness indicators in UI.
    qs=json.loads(canonical(cfg['groups'][stage]))
    for q in qs:
        n=q.get('shuffle_first',0)
        if n:
            seed=int(hashlib.sha256((pid+'|'+q['id']).encode()).hexdigest(),16)
            prefix=q['options'][:n];random.Random(seed).shuffle(prefix)
            q['options']=prefix+q['options'][n:]
    return qs
