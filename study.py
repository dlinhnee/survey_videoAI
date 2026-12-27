"""Authoritative survey flow; phase locks protect allocation and completion quotas."""
import hashlib,json,math,re,secrets,unicodedata
from datetime import datetime,timezone,timedelta
from instrument import CELLS,STAGES,canonical,all_questions
from settings import PHASES
LEASE=timedelta(minutes=30)

class SurveyError(Exception):pass
def now():return datetime.now(timezone.utc).replace(tzinfo=None)
def token_hash(token):
    if not isinstance(token,str) or not re.fullmatch('[0-9a-f]{64}',token):raise SurveyError('Phiên khảo sát không hợp lệ. Vui lòng tải lại trang.')
    return hashlib.sha256(token.encode()).hexdigest()
def validate(qs,raw):
    if not isinstance(raw,dict):raise SurveyError('Dữ liệu không hợp lệ.')
    out={}
    for q in qs:
        k=q['id'];v=raw.get(k)
        if q['type']=='scale':
            if type(v) not in (str,int) or not str(v).isdigit() or len(str(v))>2 or not q['min']<=int(v)<=q['max']:raise SurveyError('Vui lòng trả lời đủ câu hỏi theo đúng thang đo.')
            out[k]=int(v)
        elif q['type']=='text':
            if not isinstance(v,str) or not 1<=len(v.strip())<=q.get('max_length',100):raise SurveyError('Vui lòng nhập câu trả lời. Nếu không nhớ, hãy ghi “Không nhớ”.')
            out[k]=v.strip()
        else:
            if not isinstance(v,str) or v not in {x['value'] for x in q['options']}:raise SurveyError('Vui lòng trả lời đủ câu hỏi.')
            out[k]=v
            other=q.get('other_id')
            if other and v=='other':
                v=raw.get(other)
                if not isinstance(v,str) or not 1<=len(v.strip())<=100:raise SurveyError('Vui lòng ghi rõ lựa chọn Khác (tối đa 100 ký tự).')
                out[other]=v.strip()
    return out
def stats(c,phase,t):
    result={k:dict.fromkeys(('assigned','completed','primary','extra','reserved','expired'),0) for k in CELLS}
    sql="""SELECT cell, COUNT(*) AS assigned,
    SUM(CASE WHEN submitted_at IS NOT NULL THEN 1 ELSE 0 END) AS completed,
    SUM(CASE WHEN submitted_at IS NOT NULL AND quota_status='primary' THEN 1 ELSE 0 END) AS primary_count,
    SUM(CASE WHEN submitted_at IS NOT NULL AND quota_status<>'primary' THEN 1 ELSE 0 END) AS extra,
    SUM(CASE WHEN submitted_at IS NULL AND reservation_expires_at>%s THEN 1 ELSE 0 END) AS reserved,
    SUM(CASE WHEN submitted_at IS NULL AND (reservation_expires_at IS NULL OR reservation_expires_at<=%s) THEN 1 ELSE 0 END) AS expired
    FROM v40_participants WHERE study_phase=%s AND cell IS NOT NULL GROUP BY cell"""
    for row in c.execute(sql,(t,t,phase)):
        cell=row.pop('cell')
        result[cell]={k:int(row.get('primary_count' if k=='primary' else k) or 0) for k in result[cell]}
    return result
def available(q,counts):return {k:max(0,q['target_per_cell']-v['primary']-v['reserved']) for k,v in counts.items()}
def choose_cell(remaining,free,rng=None):
    rng=rng or secrets.SystemRandom()
    queue=remaining.split(',') if remaining else []
    eligible=[k for k in CELLS if free[k]>0]
    if not eligible:return None,remaining,None
    if not queue:
        queue=list(CELLS)*rng.choice((1,2));rng.shuffle(queue)
    for i,k in enumerate(queue):
        if k in eligible:
            queue.pop(i);return k,','.join(queue),'block' if len(eligible)==6 else 'quota_forced'
    return rng.choice(eligible),','.join(queue),'quota_forced'
def brand_ok(value,expected):
    def norm(s):
        s=unicodedata.normalize('NFKD',str(s or '').lower()).replace('đ','d')
        return re.sub('[^a-z0-9]','',s)
    v,e=norm(value),norm(expected)
    return v==e or (e=='lx' and v=='lxa84')

class Study:
    def __init__(self,database,revision,config):self.database=database;self.revision=revision;self.config=config
    def lock_phase(self,c,phase):
        if phase not in PHASES:raise SurveyError('Giai đoạn không hợp lệ.')
        q=c.one('SELECT * FROM v40_quota WHERE phase=%s FOR UPDATE',(phase,))
        if not q:raise SurveyError('Chưa khởi tạo database V4.0.')
        return q
    def get_person(self,c,phase,token,lock=False):
        p=c.one('SELECT * FROM v40_participants WHERE study_phase=%s AND token_hash=%s'+(' FOR UPDATE' if lock else ''),(phase,token_hash(token)))
        if not p:return None,self.config
        if p['config_revision']==self.revision:cfg=self.config
        else:
            r=c.one('SELECT config_json FROM v40_configurations WHERE revision=%s',(p['config_revision'],))
            if not r:raise SurveyError('Phiên khảo sát không còn cấu hình.')
            cfg=json.loads(r['config_json'])
        p['answers']=json.loads(p.pop('answers_json'))
        return p,cfg
    def get(self,phase,token):
        with self.database.db() as c:return self.get_person(c,phase,token)
    def consent(self,phase,token,raw):
        if validate([self.config['consent_question']],raw)['A1']=='no':return None,self.config
        with self.database.db(write=True) as c:
            q=self.lock_phase(c,phase);p,cfg=self.get_person(c,phase,token,True)
            if p:return p,cfg
            if phase!='demo' and q['frozen_revision'] not in (None,self.revision):raise SurveyError('Giai đoạn này đã khóa một phiên bản khảo sát khác. Vui lòng liên hệ nhóm nghiên cứu.')
            c.execute('INSERT INTO v40_configurations(revision,config_json) VALUES (%s,%s) ON DUPLICATE KEY UPDATE revision=revision',(self.revision,canonical(self.config)))
            t=now();pid=secrets.token_hex(12)
            c.execute('INSERT INTO v40_participants(id,token_hash,study_phase,config_revision,stage,answers_json,consent_at,last_activity_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',(pid,token_hash(token),phase,self.revision,'b_age',canonical({'A1':'yes'}),t,t))
            if phase!='demo' and not q['frozen_revision']:c.execute('UPDATE v40_quota SET frozen_revision=%s WHERE phase=%s',(self.revision,phase))
            return self.get_person(c,phase,token)
    def advance(self,phase,token,stage,raw):
        if stage not in STAGES or stage=='video':raise SurveyError('Bước khảo sát không hợp lệ.')
        with self.database.db(write=True) as c:
            q=self.lock_phase(c,phase) if stage in ('c','h') else None
            p,cfg=self.get_person(c,phase,token,True)
            if not p:raise SurveyError('Bạn cần đồng ý tham gia trước.')
            if p['stage']!=stage:return p,cfg
            vals=validate(cfg['groups'][stage],raw);ans={**p['answers'],**vals};t=now()
            next_stage=STAGES[STAGES.index(stage)+1] if stage!='h' else 'done'
            fields={'stage':next_stage,'answers_json':canonical(ans),'last_activity_at':t}
            if (stage=='b_age' and vals['AGE']=='under18') or (stage=='b_rest' and vals['S4']=='no'):
                fields.update(stage='screenout',screenout_reason='under18' if stage=='b_age' else 'no_recent_video_ads')
            elif stage=='c':
                counts=stats(c,phase,t);cell,remaining,method=choose_cell(q['remaining'],available(q,counts))
                if cell is None:
                    if all(v['primary']>=q['target_per_cell'] for v in counts.values()):fields.update(stage='closed')
                    else:raise SurveyError('Hiện các suất khảo sát đang được giữ. Vui lòng thử lại sau.')
                else:
                    fields.update(cell=cell,assigned_at=t,reservation_expires_at=t+LEASE,allocation_method=method)
                    c.execute('UPDATE v40_quota SET remaining=%s WHERE phase=%s',(remaining,phase))
            elif stage=='h':
                if not p['video_at'] or not p['cell']:raise SurveyError('Bạn cần hoàn thành video trước.')
                counts=stats(c,phase,t);cell=p['cell']
                active=bool(p['reservation_expires_at'] and p['reservation_expires_at']>t)
                primary=counts[cell]['primary']<q['target_per_cell'] and (active or available(q,counts)[cell]>0)
                fields.update(submitted_at=t,quota_status='primary' if primary else 'additional',reservation_expires_at=None)
            # Normal stages never acquire the phase lock. Reservation is fixed for 30 minutes.
            self.update(c,p,fields);return p,cfg
    def update(self,c,p,fields):
        c.execute('UPDATE v40_participants SET '+','.join(k+'=%s' for k in fields)+' WHERE id=%s',(*fields.values(),p['id']))
        for k,v in fields.items():
            if k=='answers_json':p['answers']=json.loads(v)
            else:p[k]=v
    def video_complete(self,phase,token,event):
        with self.database.db(write=True) as c:
            p,cfg=self.get_person(c,phase,token,True)
            if not p or not p['cell']:raise SurveyError('Chưa được phân nhóm.')
            if p['stage']!='video':return p,cfg
            try:
                w,cover,dur=(float(event[k]) for k in ('watched','coverage','duration'))
                expected=float(cfg['video_duration'])
                valid=event.get('ended') is True and all(math.isfinite(x) for x in (w,cover,dur)) and abs(dur-expected)<=max(.5,expected*.02) and .95<=cover<=1.001 and .95*dur<=w<=dur+.1 and abs(cover-w/dur)<=.01
                valid=valid and (now()-p['assigned_at']).total_seconds()>=.90*expected
            except (TypeError,ValueError,KeyError,ZeroDivisionError):valid=False
            if not valid:raise SurveyError('Vui lòng phát ít nhất 95% video và xem tới cuối.')
            t=now();self.update(c,p,{'stage':'d1','video_at':t,'watch_seconds':round(w,2),'coverage':round(min(1,cover),4),'last_activity_at':t});return p,cfg
    def withdraw(self,phase,token):
        with self.database.db(write=True) as c:
            self.lock_phase(c,phase);p,_=self.get_person(c,phase,token,True)
            if p:c.execute('DELETE FROM v40_participants WHERE id=%s',(p['id'],))
