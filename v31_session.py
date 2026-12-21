"""V3.1 isolated survey state. All authoritative mutations lock one phase row."""
import json,hashlib,re,secrets,math
from datetime import datetime,timezone,timedelta
from db import db
from randomization import choose_group
from v31_config import PHASES,canonical,STAGES
LEASE=timedelta(minutes=30)
class SurveyError(Exception):pass
def now():return datetime.now(timezone.utc).replace(tzinfo=None,microsecond=0)
def token_hash(token):
    if not isinstance(token,str) or not re.fullmatch('[0-9a-f]{64}',token):raise SurveyError('Phiên trình duyệt không hợp lệ.')
    return hashlib.sha256(token.encode()).hexdigest()
def lock_phase(c,phase):
    if phase not in PHASES:raise SurveyError('Giai đoạn không hợp lệ.')
    q=c.one('SELECT * FROM v31_quota WHERE phase=%s FOR UPDATE',(phase,))
    if not q:raise SurveyError('Chưa khởi tạo database V3.1.')
    return q
def snapshot(c,phase,token):
    p=c.one('SELECT p.*, s.config_json AS config_json FROM v31_participants p LEFT JOIN v31_configurations s ON s.revision=p.config_revision WHERE p.study_phase=%s AND p.token_hash=%s',(phase,token_hash(token)))
    if not p:return None,None
    raw=p.pop('config_json')
    if not raw:raise SurveyError('Không tìm thấy cấu hình phiên.')
    p['answers']=json.loads(p.pop('answers_json'))
    return p,json.loads(raw)
def get_session(phase,token):
    with db(single_read=True) as c:return snapshot(c,phase,token)
def consent(phase,token,revision,cfg):
    with db(write=True) as c:
        q=lock_phase(c,phase);p,saved=snapshot(c,phase,token)
        if p:return p,saved
        if phase!='demo' and q['frozen_revision'] not in (None,revision):raise SurveyError('Giai đoạn đã khóa bảng hỏi khác. Liên hệ nhóm nghiên cứu.')
        c.execute('INSERT INTO v31_configurations (revision,config_json) VALUES (%s,%s) ON DUPLICATE KEY UPDATE revision=revision',(revision,canonical(cfg)))
        t=now();pid=secrets.token_hex(12)
        c.execute('INSERT INTO v31_participants (id,token_hash,study_phase,config_revision,stage,answers_json,consent_at,last_activity_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',(pid,token_hash(token),phase,revision,'b_age',canonical({'A1':'yes'}),t,t))
        if phase!='demo':c.execute('UPDATE v31_quota SET frozen_revision=%s WHERE phase=%s',(revision,phase))
        return snapshot(c,phase,token)
def stats(c,phase,t):
    result={g:dict.fromkeys(('assigned','completed','primary','extra','reserved','expired'),0) for g in 'AB'}
    for p in c.execute('SELECT `condition`,submitted_at,quota_status,reservation_expires_at FROM v31_participants WHERE study_phase=%s AND `condition` IS NOT NULL',(phase,)):
        g=result[p['condition']];g['assigned']+=1
        if p['submitted_at']:
            g['completed']+=1;g['primary' if p['quota_status']=='primary' else 'extra']+=1
        elif p['reservation_expires_at'] and p['reservation_expires_at']>t:g['reserved']+=1
        else:g['expired']+=1
    return result
def available(q,counts):
    return {g:max(0,q['target_'+g.lower()]-counts[g]['primary']-counts[g]['reserved']) for g in 'AB'}
def expiry(c,q,p,t):
    if p['reservation_expires_at'] and p['reservation_expires_at']>t:return t+LEASE
    return t+LEASE if available(q,stats(c,p['study_phase'],t))[p['condition']]>0 else None
def validate_answers(qs,raw):
    if not isinstance(raw,dict):raise SurveyError('Dữ liệu không hợp lệ.')
    result={}
    for q in qs:
        k=q['id'];v=raw.get(k)
        if q['type']=='scale':
            if type(v) not in (str,int) or not str(v).isdigit() or not q['min']<=int(v)<=q['max']:raise SurveyError('Vui lòng trả lời đủ câu hỏi và đúng thang đo.')
            result[k]=int(v)
        else:
            if not isinstance(v,str) or v not in {o['value'] for o in q['options']}:raise SurveyError('Vui lòng trả lời đủ câu hỏi.')
            result[k]=v
            other=q.get('other_id')
            if other and v=='other':
                val=raw.get(other)
                if not isinstance(val,str) or not 1<=len(val.strip())<=100:raise SurveyError('Vui lòng ghi rõ lựa chọn Khác (tối đa 100 ký tự).')
                result[other]=val.strip()
    return result
def advance(phase,token,stage,raw):
    if stage not in STAGES or stage=='video':raise SurveyError('Bước khảo sát không hợp lệ.')
    with db(write=True) as c:
        q=lock_phase(c,phase);p,cfg=snapshot(c,phase,token)
        if not p:raise SurveyError('Bạn cần đồng ý tham gia trước.')
        if p['stage']!=stage:return p,cfg  # prior submission or stale tab, never overwrite
        vals=validate_answers(cfg['groups'][stage],raw)
        answers={**p['answers'],**vals}
        t=now();new_stage=STAGES[STAGES.index(stage)+1] if stage!='h' else 'done'
        if (stage=='b_age' and vals['AGE']=='under18') or (stage=='b_rest' and vals['S4']=='no'):
            reason='under18' if stage=='b_age' else 'no_recent_video_ads'
            c.execute('UPDATE v31_participants SET stage=%s,screenout_reason=%s,answers_json=%s,last_activity_at=%s WHERE id=%s',('screenout',reason,canonical(answers),t,p['id']))
        elif stage=='c':
            counts=stats(c,phase,t);free=available(q,counts)
            group,remaining,method=choose_group(q['remaining'],free)
            if not group:
                if all(counts[g]['primary']>=q['target_'+g.lower()] for g in 'AB'):
                    c.execute('UPDATE v31_participants SET stage=%s,answers_json=%s,last_activity_at=%s WHERE id=%s',('closed',canonical(answers),t,p['id']))
                    return snapshot(c,phase,token)
                raise SurveyError('Hiện các suất đang được giữ. Vui lòng thử lại sau.')
            c.execute('UPDATE v31_participants SET stage=%s,answers_json=%s,`condition`=%s,assigned_at=%s,reservation_expires_at=%s,allocation_method=%s,last_activity_at=%s WHERE id=%s',('video',canonical(answers),group,t,t+LEASE,method,t,p['id']))
            c.execute('UPDATE v31_quota SET remaining=%s WHERE phase=%s',(remaining,phase))
        elif stage=='h':
            if not p['video_at'] or not p['condition']:raise SurveyError('Cần hoàn thành video trước.')
            counts=stats(c,phase,t);g=p['condition'];valid=bool(p['reservation_expires_at'] and p['reservation_expires_at']>t)
            primary=counts[g]['primary']<q['target_'+g.lower()] and (valid or available(q,counts)[g]>0)
            status='primary' if primary else 'additional'
            c.execute('UPDATE v31_participants SET stage=%s,answers_json=%s,submitted_at=%s,quota_status=%s,last_activity_at=%s,reservation_expires_at=NULL WHERE id=%s',('done',canonical(answers),t,status,t,p['id']))
        else:
            ex=expiry(c,q,p,t) if p['condition'] else None
            c.execute('UPDATE v31_participants SET stage=%s,answers_json=%s,reservation_expires_at=%s,last_activity_at=%s WHERE id=%s',(new_stage,canonical(answers),ex,t,p['id']))
        return snapshot(c,phase,token)
def video_complete(phase,token,event):
    with db(write=True) as c:
        q=lock_phase(c,phase);p,cfg=snapshot(c,phase,token)
        if not p or not p['condition']:raise SurveyError('Chưa được phân nhóm.')
        if p['stage']!='video':return p,cfg
        try:
            w=float(event['watched']);cover=float(event['coverage']);dur=float(event['duration']);expected=float(cfg['video_duration'])
            valid=event.get('ended') is True and all(math.isfinite(x) for x in (w,cover,dur)) and abs(dur-expected)<=max(.5,expected*.02) and .95<=cover<=1.001 and .95*dur<=w<=dur+.1 and abs(cover-w/dur)<=.01
        except (KeyError,TypeError,ValueError,ZeroDivisionError):valid=False
        if not valid:raise SurveyError('Vui lòng phát ít nhất 95% video và xem tới cuối.')
        t=now();ex=expiry(c,q,p,t)
        c.execute('UPDATE v31_participants SET stage=%s,video_at=%s,watch_seconds=%s,coverage=%s,last_activity_at=%s,reservation_expires_at=%s WHERE id=%s',('d1',t,round(w,2),round(min(1,cover),4),t,ex,p['id']))
        return snapshot(c,phase,token)
def withdraw(phase,token):
    with db(write=True) as c:
        lock_phase(c,phase);p,_=snapshot(c,phase,token)
        if p:c.execute('DELETE FROM v31_participants WHERE id=%s',(p['id'],))
