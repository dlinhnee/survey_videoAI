import sys,unittest,sqlite3,tempfile,io,json,threading
from pathlib import Path
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import v31_session as sm
import v31_export as ex
from v31_config import load_config,display_questions,all_questions
from openpyxl import load_workbook
sqlite3.register_adapter(datetime,lambda d:d.isoformat(' '))
sqlite3.register_converter('DATETIME',lambda b:datetime.fromisoformat(b.decode()))
class Adapter:
    def __init__(self,c):self.c=c
    def sql(self,s):return s.replace(' FOR UPDATE','').replace('%s','?').replace(' ON DUPLICATE KEY UPDATE revision=revision',' ON CONFLICT(revision) DO NOTHING')
    def execute(self,s,a=()):
        r=self.c.execute(self.sql(s),a);return [dict(x) for x in r.fetchall()] if r.description else []
    def one(self,s,a=()):
        r=self.execute(s,a);return r[0] if r else None
class TestV31(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.rev,cls.cfg=load_config('demo')
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=self.temp.name+'/test.db'
        conn=sqlite3.connect(self.path)
        conn.executescript("""
        CREATE TABLE v31_quota(phase TEXT PRIMARY KEY,target_a INT,target_b INT,remaining TEXT DEFAULT '',frozen_revision TEXT);
        INSERT INTO v31_quota(phase,target_a,target_b) VALUES('demo',150,150),('pilot',150,150),('official',150,150);
        CREATE TABLE v31_configurations(revision TEXT PRIMARY KEY,config_json TEXT);
        CREATE TABLE v31_participants(id TEXT PRIMARY KEY,token_hash TEXT UNIQUE,study_phase TEXT,config_revision TEXT,stage TEXT,answers_json TEXT,`condition` TEXT,consent_at DATETIME,assigned_at DATETIME,video_at DATETIME,submitted_at DATETIME,last_activity_at DATETIME,reservation_expires_at DATETIME,allocation_method TEXT,quota_status TEXT,screenout_reason TEXT,watch_seconds REAL,coverage REAL);
        CREATE TABLE participants(id TEXT PRIMARY KEY);INSERT INTO participants VALUES('legacy');
        """)
        conn.close()
        self.p1=patch.object(sm,'db',self.db);self.p2=patch.object(ex,'db',self.db);self.p1.start();self.p2.start()
    def tearDown(self):self.p1.stop();self.p2.stop();self.temp.cleanup()
    @contextmanager
    def db(self,write=False,single_read=False):
        conn=sqlite3.connect(self.path,timeout=30,detect_types=sqlite3.PARSE_DECLTYPES);conn.row_factory=sqlite3.Row
        try:
            conn.execute('BEGIN IMMEDIATE' if write else 'BEGIN');yield Adapter(conn);conn.commit()
        except BaseException:conn.rollback();raise
        finally:conn.close()
    def token(self,i):return format(i,'064x')
    def values(self,stage):
        d={}
        for q in self.cfg['groups'][stage]:
            d[q['id']]=str(q['max']) if q['type']=='scale' else q['options'][0]['value']
        if stage=='b_age':d['AGE']='18_24'
        if stage=='c':d['ATT2']='2'
        return d
    def start(self,i,phase='demo'):
        token=self.token(i);sm.consent(phase,token,self.rev,self.cfg)
        for stage in ('b_age','b_rest','c'):sm.advance(phase,token,stage,self.values(stage))
        return sm.get_session(phase,token)[0]
    def finish(self,i,phase='demo'):
        token=self.token(i);p,_=sm.get_session(phase,token)
        sm.video_complete(phase,token,{'watched':10,'coverage':1,'duration':10,'ended':True})
        for stage in ('d1','ba','ads','f','g','h'):
            vals=self.values(stage)
            if stage=='f':vals['MC1']='ai' if p['condition']=='A' else 'none'
            sm.advance(phase,token,stage,vals)
        return sm.get_session(phase,token)[0]
    def test_questions(self):
        self.assertEqual(len(all_questions(self.cfg)),38)
        self.assertNotIn('ATT1',[q['id'] for q in all_questions(self.cfg)])
        self.assertEqual([q['id'] for q in self.cfg['groups']['c']][4:7],['GS5','ATT2','GS6'])
        f1=display_questions(self.cfg,'f','abc');f2=display_questions(self.cfg,'f','abc')
        self.assertEqual(f1,f2);self.assertEqual(f1[0]['options'][-1]['value'],'dont_remember')
        self.assertEqual([q['id'] for q in f1],['MC1','MC2'])
        with self.assertRaises(ValueError):load_config('official')
    def test_screening(self):
        t=self.token(1);sm.consent('demo',t,self.rev,self.cfg)
        p,_=sm.advance('demo',t,'b_age',{'AGE':'under18'});self.assertEqual(p['stage'],'screenout');self.assertIsNone(p['condition'])
        t=self.token(2);sm.consent('demo',t,self.rev,self.cfg);sm.advance('demo',t,'b_age',self.values('b_age'))
        p,_=sm.advance('demo',t,'b_rest',{'SMFREQ':'under4','S4':'no'});self.assertEqual(p['stage'],'screenout');self.assertIsNone(p['condition'])
    def test_no_back_and_scale(self):
        p=self.start(1);t=self.token(1);g=p['condition'];self.assertEqual(p['stage'],'video')
        p,_=sm.advance('demo',t,'c',{});self.assertEqual(p['condition'],g)
        with self.assertRaises(sm.SurveyError):sm.video_complete('demo',t,{'watched':3,'coverage':.3,'duration':10,'ended':True})
        sm.video_complete('demo',t,{'watched':10,'coverage':1,'duration':10,'ended':True})
        p,_=sm.video_complete('demo',t,{});self.assertEqual(p['stage'],'d1')
        sm.advance('demo',t,'d1',self.values('d1'))
        with self.assertRaises(sm.SurveyError):sm.advance('demo',t,'ba',{**self.values('ba'),'BA1':'10'})
        # Stale screen cannot overwrite an answer after progressing.
        sm.advance('demo',t,'ba',self.values('ba'));p,_=sm.advance('demo',t,'ba',{**self.values('ba'),'BA1':'1'});self.assertEqual(p['answers']['BA1'],7)
    def test_export_and_legacy(self):
        p=self.start(1);p=self.finish(1)
        self.assertEqual(p['answers']['AI1'],10)
        q,c,heads,rows,cfgs=ex.snapshot('demo')
        self.assertEqual(rows[0]['DISCLOSE'],int(p['condition']=='A'))
        self.assertEqual(rows[0]['GS1'],5);self.assertEqual(rows[0]['BA1'],7);self.assertEqual(rows[0]['AI1'],10)
        self.assertNotIn('respondent_name',heads);self.assertNotIn('token_hash',heads);self.assertEqual(rows[0]['quality_flags'],'')
        self.assertNotIn('ATT1',heads)
        wb=load_workbook(io.BytesIO(ex.workbook_bytes(heads,rows,cfgs,'demo',c)))
        self.assertEqual(wb.sheetnames,['Responses','Demographics','Quality Flags','Codebook','Summary'])
        self.assertEqual(wb['Responses'].cell(2,heads.index('AI1')+1).value,10)
        self.assertEqual(ex.safe('=1+1'),"'=1+1")
        with self.db() as db:self.assertEqual(db.one('SELECT id FROM participants')['id'],'legacy')
        sm.withdraw('demo',self.token(1));self.assertEqual(ex.snapshot('demo')[3],[])
    def test_legacy_attention(self):
        p=self.start(1);p=self.finish(1)
        old=json.loads(json.dumps(self.cfg))
        old['groups']['f'].insert(0,{'id': 'ATT1', 'type': 'choice', 'text': 'Video bạn vừa xem quảng cáo cho sản phẩm nào?', 'options': [{'value': 'tumbler', 'label': 'Bình giữ nhiệt'}, {'value': 'lunchbox', 'label': 'Hộp đựng cơm'}, {'value': 'water_filter', 'label': 'Bình lọc nước'}, {'value': 'kettle', 'label': 'Ấm đun nước'}, {'value': 'dont_remember', 'label': 'Tôi không nhớ'}], 'shuffle_first': 4})
        self.assertNotIn('ATT1_fail',ex.quality(p,p['answers'],self.cfg))
        self.assertIn('ATT1_fail',ex.quality(p,{**p['answers'],'ATT1':'dont_remember'},old))
        self.assertNotIn('ATT1_fail',ex.quality(p,{**p['answers'],'ATT1':'tumbler'},old))
    def test_expiry_and_phase(self):
        p=self.start(1)
        with self.db(write=True) as c:c.execute('UPDATE v31_participants SET reservation_expires_at=%s WHERE id=%s',(sm.now()-timedelta(minutes=31),p['id']))
        p2=self.finish(1);self.assertEqual(p2['condition'],p['condition']);self.assertEqual(p2['quota_status'],'primary')
        self.start(2,'pilot');self.assertEqual(len(ex.snapshot('pilot')[3]),1);self.assertEqual(len(ex.snapshot('demo')[3]),1)
    def test_concurrent_300(self):
        def run(i):self.start(i);return self.finish(i)
        with ThreadPoolExecutor(max_workers=12) as exr:people=list(exr.map(run,range(1,301)))
        self.assertEqual(sum(p['condition']=='A' and p['quota_status']=='primary' for p in people),150)
        self.assertEqual(sum(p['condition']=='B' and p['quota_status']=='primary' for p in people),150)
        self.assertEqual(len({p['id'] for p in people}),300)
if __name__=='__main__':unittest.main()
