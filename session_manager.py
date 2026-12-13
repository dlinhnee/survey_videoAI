"""Phase-level locking serializes all writers. No external effects before commit."""
import hashlib, json, re, secrets, math
from datetime import datetime, timezone, timedelta
from db import db
from config import canonical, DEMO_ALLOWED, PHASES
from randomization import choose_group

LEASE=timedelta(minutes=30)
class SurveyError(Exception): pass

def now(): return datetime.now(timezone.utc).replace(tzinfo=None,microsecond=0)
def token_hash(token):
    if not isinstance(token,str) or not re.fullmatch('[0-9a-f]{64}',token):raise SurveyError('Phiên trình duyệt không hợp lệ.')
    return hashlib.sha256(token.encode()).hexdigest()
def lock_phase(c,phase):
    if phase not in PHASES:raise SurveyError('Giai đoạn không hợp lệ.')
    q=c.one('SELECT * FROM study_quota WHERE phase=%s FOR UPDATE',(phase,))
    if q is None:raise SurveyError('Chưa khởi tạo quota.')
    return q

def find(c,phase,token):
    return c.one('SELECT * FROM participants WHERE token_hash=%s AND study_phase=%s',(token_hash(token),phase))
def find_snapshot(c,phase,token):
    p=c.one('SELECT p.*, s.config_json AS session_config_json FROM participants p LEFT JOIN survey_configurations s ON s.revision=p.config_revision WHERE p.token_hash=%s AND p.study_phase=%s',(token_hash(token),phase))
    if p:
        raw=p.pop('session_config_json')
        if raw is None:raise SurveyError('Thiếu cấu hình phiên.')
        return p,json.loads(raw)
    return None,None

def get_session(phase,token):
    with db(single_read=True) as c:
        return find_snapshot(c,phase,token)

def consent(phase,token,revision,cfg,*,return_state=False):
    with db(write=True) as c:
        q=lock_phase(c,phase); p,saved=find_snapshot(c,phase,token)
        if p:return (p,saved) if return_state else p
        if phase!='demo' and q['frozen_revision'] not in (None,revision):raise SurveyError('Giai đoạn đã khóa cấu hình khác.')
        c.execute('INSERT INTO survey_configurations (revision,config_json) VALUES (%s,%s) ON DUPLICATE KEY UPDATE revision=revision',(revision,canonical(cfg)))
        t=now(); pid=secrets.token_hex(12); th=token_hash(token)
        c.execute('INSERT INTO participants (id,token_hash,study_phase,config_revision,consent_at,last_activity_at) VALUES (%s,%s,%s,%s,%s,%s)',(pid,th,phase,revision,t,t))
        if phase!='demo':c.execute('UPDATE study_quota SET frozen_revision=%s WHERE phase=%s',(revision,phase))
        p=dict.fromkeys(('condition','assigned_at','reservation_expires_at','allocation_method','video_at','watch_seconds','coverage','submitted_at','manipulation','quota_status'))
        p.update(id=pid,token_hash=th,study_phase=phase,config_revision=revision,consent_at=t,last_activity_at=t)
        return (p,cfg) if return_state else p

def stats(c,phase,t):
    result={g:{'assigned':0,'completed':0,'primary':0,'extra':0,'reserved':0,'expired':0} for g in 'AB'}
    for p in c.execute('SELECT `condition`,submitted_at,quota_status,reservation_expires_at FROM participants WHERE study_phase=%s AND `condition` IS NOT NULL',(phase,)):
        g=result[p['condition']];g['assigned']+=1
        if p['submitted_at']:
            g['completed']+=1;g['primary' if p['quota_status']=='primary' else 'extra']+=1
        elif p['reservation_expires_at'] and p['reservation_expires_at']>t:g['reserved']+=1
        else:g['expired']+=1
    return result

def available(q,counts):return {g:max(0,q['target_'+g.lower()]-counts[g]['primary']-counts[g]['reserved']) for g in 'AB'}
def validate_profile(profile):
    name=str(profile.get('respondent_name') or '').strip()
    year=profile.get('birth_year')
    if len(name)>100 or (year is not None and (type(year)!=int or not 1900<=year<=now().year)):raise SurveyError('Tên hoặc năm sinh không hợp lệ.')
    fields=['gender','education','occupation','ad_frequency']
    if any(profile.get(k) not in DEMO_ALLOWED[k] for k in fields):raise SurveyError('Vui lòng hoàn thành thông tin cá nhân.')
    age=now().year-year if year is not None else None
    age_group='prefer_not' if age is None else 'under_18_est' if age<18 else '18_24' if age<=24 else '25_34' if age<=34 else '35_44' if age<=44 else '45_54' if age<=54 else '55_plus'
    return (name or None,year,age_group,*[profile[k] for k in fields])

def assign(phase,token,profile,*,return_state=False):
    values=validate_profile(profile)
    with db(write=True) as c:
        q=lock_phase(c,phase); p,cfg=find_snapshot(c,phase,token)
        if not p:raise SurveyError('Vui lòng đồng ý tham gia trước.')
        if p['condition']:return (p,cfg) if return_state else p # idempotent
        t=now(); counts=stats(c,phase,t); free=available(q,counts)
        group,remaining,method=choose_group(q['remaining'],free)
        if not group:
            if all(counts[g]['primary']>=q['target_'+g.lower()] for g in 'AB'):raise SurveyError('Khảo sát đã đủ số lượng mẫu. Cảm ơn bạn!')
            raise SurveyError('Hiện các suất đang được giữ. Vui lòng quay lại sau.')
        c.execute('INSERT INTO demographics (participant_id,respondent_name,birth_year,age_group,gender,education,occupation,ad_frequency) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',(p['id'],*values))
        c.execute('UPDATE participants SET `condition`=%s,assigned_at=%s,last_activity_at=%s,reservation_expires_at=%s,allocation_method=%s WHERE id=%s',(group,t,t,t+LEASE,method,p['id']))
        c.execute('UPDATE study_quota SET remaining=%s WHERE phase=%s',(remaining,phase))
        p.update(condition=group,assigned_at=t,last_activity_at=t,reservation_expires_at=t+LEASE,allocation_method=method)
        return (p,cfg) if return_state else p

def reservation_expiry(c,q,p,t):
    """Never renew expired reservation if no vacancy; preserve original arm."""
    if p['reservation_expires_at'] and p['reservation_expires_at']>t:
        expiry=t+LEASE
    elif available(q,stats(c,p['study_phase'],t))[p['condition']]>0:
        expiry=t+LEASE
    else: expiry=None
    return expiry

def renew(c,q,p,t):
    expiry=reservation_expiry(c,q,p,t)
    c.execute('UPDATE participants SET last_activity_at=%s,reservation_expires_at=%s WHERE id=%s',(t,expiry,p['id']))
    return expiry

def resume(phase,token):
    with db(write=True) as c:
        q=lock_phase(c,phase); p=find(c,phase,token)
        if not p or not p['condition'] or p['submitted_at']:return p
        renew(c,q,p,now());return find(c,phase,token)

def video_complete(phase,token,event,*,return_state=False):
    with db(write=True) as c:
        q=lock_phase(c,phase);p,cfg=find_snapshot(c,phase,token)
        if not p or not p['condition']:raise SurveyError('Chưa được phân nhóm.')
        if p['video_at'] or p['submitted_at']:return (p,cfg) if return_state else None
        try:
            watched=float(event['watched']); coverage=float(event['coverage']); duration=float(event['duration']); expected=float(cfg['video_duration'])
            valid=event.get('ended') is True and all(math.isfinite(x) for x in (watched,coverage,duration)) and abs(duration-expected)<=max(.5,expected*.02) and .95<=coverage<=1.001 and .95*duration<=watched<=duration+0.1 and abs(coverage-watched/duration)<=.01
        except (KeyError,TypeError,ValueError,ZeroDivisionError):valid=False
        if not valid:raise SurveyError('Vui lòng phát ít nhất 95% video và xem tới cuối.')
        t=now(); expiry=reservation_expiry(c,q,p,t)
        w=round(watched,2); cover=round(min(1,coverage),4)
        c.execute('UPDATE participants SET video_at=%s,watch_seconds=%s,coverage=%s,last_activity_at=%s,reservation_expires_at=%s WHERE id=%s',(t,w,cover,t,expiry,p['id']))
        p.update(video_at=t,watch_seconds=w,coverage=cover,last_activity_at=t,reservation_expires_at=expiry)
        return (p,cfg) if return_state else None

def submit(phase,token,answers,manipulation,ai_familiarity,*,return_state=False):
    with db(write=True) as c:
        q=lock_phase(c,phase);p,cfg=find_snapshot(c,phase,token)
        if not p or not p['video_at']:raise SurveyError('Bạn cần xem hết video trước.')
        if p['submitted_at']:return (p,cfg) if return_state else p['quota_status']
        keys={x['id'] for x in cfg['questions']}
        if set(answers)!=keys or any(type(v)!=int or not 1<=v<=7 for v in answers.values()) or manipulation not in ('yes','no','unsure') or ai_familiarity not in DEMO_ALLOWED['ai_familiarity']:raise SurveyError('Vui lòng trả lời đủ câu hỏi.')
        t=now(); counts=stats(c,phase,t); g=p['condition']; target=q['target_'+g.lower()]
        # A valid reservation already occupies one slot. An expired respondent can
        # claim only an unreserved vacancy; otherwise save as extra, never change arm.
        valid_res=bool(p['reservation_expires_at'] and p['reservation_expires_at']>t)
        primary=counts[g]['primary']<target and (valid_res or available(q,counts)[g]>0)
        status='primary' if primary else 'additional'
        c.many('INSERT INTO answers (participant_id,item,score) VALUES (%s,%s,%s)',[(p['id'],k,answers[k]) for k in sorted(keys)])
        c.execute('UPDATE demographics SET ai_familiarity=%s WHERE participant_id=%s',(ai_familiarity,p['id']))
        c.execute('UPDATE participants SET submitted_at=%s,manipulation=%s,quota_status=%s,last_activity_at=%s,reservation_expires_at=NULL WHERE id=%s',(t,manipulation,status,t,p['id']))
        p.update(submitted_at=t,manipulation=manipulation,quota_status=status,last_activity_at=t,reservation_expires_at=None)
        return (p,cfg) if return_state else status

def withdraw(phase,token):
    with db(write=True) as c:
        lock_phase(c,phase);p=find(c,phase,token)
        if p:
            c.execute('DELETE FROM answers WHERE participant_id=%s',(p['id'],))
            c.execute('DELETE FROM demographics WHERE participant_id=%s',(p['id'],))
            c.execute('DELETE FROM participants WHERE id=%s',(p['id'],))
