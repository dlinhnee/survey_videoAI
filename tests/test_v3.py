"""Offline integration tests: real service functions with a serialized SQLite adapter.
Not a substitute for live TiDB lock/concurrency or browser tests.
"""
import sys, unittest, sqlite3, tempfile, threading, io
from pathlib import Path
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import session_manager as sm
import export_data as ex
from config import load_config
from randomization import choose_group
from survey_excel_runtime import workbook_bytes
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
    def many(self,s,a):self.c.executemany(self.sql(s),a)

class TestV3(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=self.temp.name+'/test.db';self.rev,self.cfg=load_config('demo');self.answers={x['id']:3 for x in self.cfg['questions']}
        conn=sqlite3.connect(self.path)
        conn.executescript('''CREATE TABLE study_quota(phase TEXT PRIMARY KEY,target_a INT,target_b INT,remaining TEXT DEFAULT '',frozen_revision TEXT);
        INSERT INTO study_quota(phase,target_a,target_b) VALUES ('demo',150,150),('pilot',150,150),('official',150,150);
        CREATE TABLE survey_configurations(revision TEXT PRIMARY KEY,config_json TEXT);
        CREATE TABLE participants(id TEXT PRIMARY KEY,token_hash TEXT UNIQUE,study_phase TEXT,config_revision TEXT,`condition` TEXT,consent_at DATETIME,assigned_at DATETIME,last_activity_at DATETIME,reservation_expires_at DATETIME,allocation_method TEXT,video_at DATETIME,watch_seconds REAL,coverage REAL,submitted_at DATETIME,manipulation TEXT,quota_status TEXT);
        CREATE TABLE demographics(participant_id TEXT PRIMARY KEY,respondent_name TEXT,birth_year INT,age_group TEXT,gender TEXT,education TEXT,occupation TEXT,ad_frequency TEXT,ai_familiarity TEXT);
        CREATE TABLE answers(participant_id TEXT,item TEXT,score INT,PRIMARY KEY(participant_id,item));''');conn.close()
        self.patch1=patch.object(sm,'db',self.db);self.patch2=patch.object(ex,'db',self.db);self.patch1.start();self.patch2.start()
        self.profile={'respondent_name':'=1+1','birth_year':2005,'gender':'female','education':'bachelor','occupation':'student','ad_frequency':'often'}
    def tearDown(self):self.patch1.stop();self.patch2.stop();self.temp.cleanup()
    @contextmanager
    def db(self,write=False,single_read=False):
        conn=sqlite3.connect(self.path,timeout=30,detect_types=sqlite3.PARSE_DECLTYPES);conn.row_factory=sqlite3.Row
        try:
            conn.execute('BEGIN IMMEDIATE' if write else 'BEGIN');yield Adapter(conn);conn.commit()
        except BaseException:conn.rollback();raise
        finally:conn.close()
    def token(self,i):return format(i,'064x')
    def assign(self,i,phase='demo'):
        t=self.token(i);sm.consent(phase,t,self.rev,self.cfg);return sm.assign(phase,t,self.profile)
    def finish(self,i,phase='demo'):
        t=self.token(i);p,_=sm.get_session(phase,t);sm.video_complete(phase,t,{'watched':10,'coverage':1,'duration':10,'ended':True});return sm.submit(phase,t,self.answers,'yes' if p['condition']=='A' else 'no','4')
    def test_concurrent_300(self):
        with ThreadPoolExecutor(max_workers=12) as pool:list(pool.map(self.assign,range(1,301)))
        with ThreadPoolExecutor(max_workers=12) as pool:result=list(pool.map(self.finish,range(1,301)))
        self.assertEqual(result.count('primary'),300)
        q,c,h,rows,cfg=ex.snapshot('demo');self.assertEqual([c[g]['primary'] for g in 'AB'],[150,150]);self.assertEqual([c[g]['reserved'] for g in 'AB'],[0,0]);self.assertEqual(len(rows),300)
        with self.assertRaises(sm.SurveyError):self.assign(301)
        self.assertEqual(self.finish(1),'primary')
        self.assertNotIn('token_hash',h);self.assertNotIn('respondent_name',h)
        wb=load_workbook(io.BytesIO(workbook_bytes(ex.csv_text(h,rows),cfg,ex.QUALITY_LABELS,'demo')));self.assertEqual(wb.sheetnames,['Responses','Demographics','Quality Flags','Codebook','Summary']);self.assertEqual(wb['Responses'].max_row,301)
    def test_expiry_late_and_resume(self):
        with self.db(True) as c:c.execute('UPDATE study_quota SET target_a=1,target_b=1 WHERE phase=%s',('demo',))
        p=self.assign(1);g=p['condition'];other=self.assign(2);self.assertNotEqual(other['condition'],g)
        with self.db(True) as c:c.execute('UPDATE participants SET reservation_expires_at=%s WHERE id=%s',(sm.now()-timedelta(seconds=1),p['id']))
        self.assertEqual(self.assign(3)['condition'],g)
        self.assertEqual(sm.resume('demo',self.token(1))['condition'],g)
        self.assertEqual(self.finish(1),'additional');self.assertEqual(self.finish(3),'primary');self.assertEqual(self.finish(2),'primary')
        _,c,h,rows,_=ex.snapshot('demo');self.assertEqual([c[g]['primary'] for g in 'AB'],[1,1]);self.assertEqual(c[g]['extra'],1)
        sm.withdraw('demo',self.token(3));self.assertEqual(self.assign(4)['condition'],g);self.assertEqual(self.finish(4),'primary')
    def test_duplicate_and_phase_isolation(self):
        with ThreadPoolExecutor(max_workers=8) as pool:p=list(pool.map(self.assign,[1]*8))
        self.assertEqual(len({x['id'] for x in p}),1);self.assertEqual(len({x['condition'] for x in p}),1)
        with self.assertRaises(sm.SurveyError):sm.video_complete('demo',self.token(1),{'watched':5,'coverage':.5,'duration':10,'ended':True})
        sm.video_complete('demo',self.token(1),{'watched':10,'coverage':1,'duration':10,'ended':True})
        with self.assertRaises(sm.SurveyError):sm.submit('demo',self.token(1),{},'yes','4')
        with ThreadPoolExecutor(max_workers=8) as pool:r=list(pool.map(self.finish,[1]*8))
        self.assertEqual(r,['primary']*8);self.assertEqual(len(ex.snapshot('demo')[3]),1)
        self.assign(2,'pilot');self.assertEqual(len(ex.snapshot('pilot')[3]),1);self.assertEqual(len(ex.snapshot('official')[3]),0)
        _,_,h,rows,cfg=ex.snapshot('demo',True);self.assertIn("'=1+1",ex.csv_text(h,rows))
        wb=load_workbook(io.BytesIO(workbook_bytes(ex.csv_text(h,rows,safe=False),cfg,ex.QUALITY_LABELS,'demo')));ws=wb['Responses'];self.assertEqual(ws.cell(2,h.index('respondent_name')+1).data_type,'s')
    def test_unassigned_and_block(self):
        sm.consent('demo',self.token(1),self.rev,self.cfg);_,c,h,rows,cfg=ex.snapshot('demo');self.assertEqual(sum(x['assigned'] for x in c.values()),0);self.assertEqual(rows[0]['session_status'],'consented')
        workbook_bytes(ex.csv_text(h,rows),cfg,ex.QUALITY_LABELS,'demo')
        g,r,method=choose_group('AB',{'A':0,'B':1});self.assertEqual((g,r,method),('B','AB','quota_forced'))
        self.assertEqual(choose_group('AB',{'A':0,'B':0})[0],None)
if __name__=='__main__':unittest.main()
