"""Read-only snapshots, no session tokens, optional names with CSV formula defense."""
import csv,io,json
from db import db
from session_manager import stats,now
from config import DEMO_ALLOWED,PHASES

QUALITY_LABELS={'not_submitted':'Chưa gửi khảo sát','video_not_recorded':'Chưa ghi nhận video','low_or_missing_coverage':'Coverage dưới 95% hoặc thiếu','missing_or_invalid_watch_time':'Thời lượng phát thiếu hoặc không hợp lệ','missing_or_invalid_answers':'Thiếu hoặc sai điểm Likert','missing_demographics':'Thiếu thông tin nhân khẩu học','manipulation_mismatch':'Manipulation check khác kỳ vọng','uniform_likert':'Tất cả điểm giống nhau','invalid_timestamp_order':'Thứ tự thời gian không hợp lệ'}

def flags(p,scores,demo,cfg):
    if not p['submitted_at']:return ['not_submitted']+([] if p['video_at'] else ['video_not_recorded'])
    out=[];keys=[q['id'] for q in cfg['questions']]
    if not p['video_at']:out.append('video_not_recorded')
    if p['coverage'] is None or not .95<=p['coverage']<=1.001:out.append('low_or_missing_coverage')
    if p['watch_seconds'] is None or not 0<p['watch_seconds']<=7200:out.append('missing_or_invalid_watch_time')
    if any(k not in scores or not 1<=scores[k]<=7 for k in keys):out.append('missing_or_invalid_answers')
    if any(demo.get(k) not in vals for k,vals in DEMO_ALLOWED.items()):out.append('missing_demographics')
    if p['manipulation']!=('yes' if p['condition']=='A' else 'no'):out.append('manipulation_mismatch')
    if len(keys)>1 and all(k in scores for k in keys) and len({scores[k] for k in keys})==1:out.append('uniform_likert')
    t=[p[k] for k in ('consent_at','assigned_at','video_at','submitted_at') if p[k]]
    if t!=sorted(t):out.append('invalid_timestamp_order')
    return out

def snapshot(phase,include_names=False):
    if phase not in PHASES:raise ValueError('Invalid phase')
    with db() as c:
        t=now(); q=c.one('SELECT * FROM study_quota WHERE phase=%s',(phase,)); counts=stats(c,phase,t)
        people=c.execute('SELECT id, study_phase, config_revision, `condition`, consent_at, assigned_at, last_activity_at, reservation_expires_at, allocation_method, video_at, watch_seconds, coverage, submitted_at, manipulation, quota_status FROM participants WHERE study_phase=%s ORDER BY consent_at,id',(phase,))
        configs={r['revision']:json.loads(r['config_json']) for r in c.execute('SELECT revision,config_json FROM survey_configurations')}
        fields='d.participant_id,d.birth_year,d.age_group,d.gender,d.education,d.occupation,d.ad_frequency,d.ai_familiarity'+(',d.respondent_name' if include_names else '')
        demos={r['participant_id']:r for r in c.execute('SELECT '+fields+' FROM demographics d JOIN participants p ON p.id=d.participant_id WHERE p.study_phase=%s',(phase,))}
        scores={}
        for r in c.execute('SELECT a.participant_id,a.item,a.score FROM answers a JOIN participants p ON p.id=a.participant_id WHERE p.study_phase=%s',(phase,)):scores.setdefault(r['participant_id'],{})[r['item']]=r['score']
    keys=sorted({q['id'] for cfg in configs.values() for q in cfg['questions']},key=lambda k:(k[:2]!='AS',int(k[2:])))
    personal=['birth_year','age_group','gender','education','occupation','ad_frequency','ai_familiarity']+(['respondent_name'] if include_names else [])
    meta=['consent_at','assigned_at','video_at','watch_seconds','coverage','submitted_at','manipulation','last_activity_at','reservation_expires_at','allocation_method','quota_status']
    headers=['respondent_id','group','ai_disclosure','completed','session_status',*meta,*keys,*personal,'study_phase','elapsed_seconds','quality_flags','config_revision']
    out=[]
    for p in people:
        d=demos.get(p['id'],{});s=scores.get(p['id'],{});g=p['condition'];done=bool(p['submitted_at']);cfg=configs[p['config_revision']]
        status='completed' if done else 'consented' if not g else 'reserved' if p['reservation_expires_at'] and p['reservation_expires_at']>t else 'expired'
        row={'respondent_id':p['id'],'group':g,'ai_disclosure':None if not g else int(g=='A'),'completed':int(done),'session_status':status,**{k:p[k] for k in meta},**{k:s.get(k) for k in keys},**{k:d.get(k) for k in personal},'study_phase':phase,'elapsed_seconds':(p['submitted_at']-p['consent_at']).total_seconds() if done else None,'quality_flags':';'.join(flags(p,s,d,cfg)),'config_revision':p['config_revision']}
        out.append(row)
    return q,counts,headers,out,configs

def csv_text(headers,rows,*,safe=True):
    out=io.StringIO();w=csv.DictWriter(out,fieldnames=headers);w.writeheader()
    for row in rows:
        row=dict(row)
        if safe and row.get('respondent_name') and row['respondent_name'].lstrip().startswith(('=','+','-','@')):row['respondent_name']="'"+row['respondent_name']
        w.writerow(row)
    return '\ufeff'+out.getvalue()
