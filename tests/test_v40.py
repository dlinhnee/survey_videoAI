import io,json,sqlite3,tempfile,unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from dataclasses import replace
from unittest.mock import patch
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from settings import Settings
from instrument import load_config,all_questions,CELLS,display_questions
from study import Study,SurveyError,now,brand_ok
from storage import Database
from server import create_app
import exports

class Flow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.rev,cls.cfg=load_config('demo')
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.s=Settings('demo','sqlite',{},Path(self.tmp.name)/'test.sqlite3','test-admin-password-long',False,75)
        self.db=Database(self.s);self.study=Study(self.db,self.rev,self.cfg)
    def tearDown(self):self.tmp.cleanup()
    def token(self,i):return format(i,'064x')
    def values(self,stage,cell=None):
        d={}
        for q in self.cfg['groups'][stage]:
            if q['id']=='BR1' and cell:
                brand=self.cfg['stimuli'][cell.rsplit('_',1)[0]]['brand']
                d[q['id']]=next(o['value'] for o in q['options'] if brand_ok(o['value'],brand))
            elif q['type']=='scale':d[q['id']]=q['max']
            elif q['type']=='text':d[q['id']]=self.cfg['stimuli'][cell.rsplit('_',1)[0]]['brand'] if cell else 'Không nhớ'
            else:d[q['id']]=q['options'][0]['value']
        if stage=='b_age':d['AGE']='18_24'
        if stage=='c':d['ATT2']=2
        if stage=='f' and cell:d['MC1']='ai' if cell.endswith('_A') else 'none'
        return d
    def start(self,i,phase='demo'):
        t=self.token(i);self.study.consent(phase,t,{'A1':'yes'})
        for st in ('b_age','b_rest','c'):p,_=self.study.advance(phase,t,st,self.values(st))
        return p
    def finish(self,i,phase='demo'):
        t=self.token(i);p,_=self.study.get(phase,t);cell=p['cell']
        # Simulate the real elapsed watch time without sleeping 10 sec per test.
        with self.db.db(write=True) as c:c.execute('UPDATE v40_participants SET assigned_at=%s WHERE id=%s',(now()-timedelta(seconds=12),p['id']))
        self.study.video_complete(phase,t,{'watched':10,'coverage':1,'duration':10,'ended':True})
        for st in ('d1','ba','ads','f','g','h'):p,_=self.study.advance(phase,t,st,self.values(st,cell))
        return p
    def test_instrument(self):
        self.assertEqual(len(all_questions(self.cfg)),39)
        self.assertEqual([q['id'] for q in self.cfg['groups']['f']],['BR1','MC1','MC2'])
        br=self.cfg['groups']['f'][0]
        self.assertEqual(br['type'],'choice')
        self.assertEqual(len(br['options']),3)
        for product in self.cfg['stimuli'].values():
            self.assertEqual(sum(brand_ok(o['value'],product['brand']) for o in br['options']),1)
        self.assertTrue('thương hiệu' in self.cfg['sections']['ba']['instructions'])
        self.assertTrue(all(x not in self.cfg['sections']['ba']['instructions'] for x in ('NORD','LX','Nét Việt')))
        self.assertFalse('ATT1' in [q['id'] for q in all_questions(self.cfg)])
        self.assertEqual(display_questions(self.cfg,'f','abc'),display_questions(self.cfg,'f','abc'))
        self.assertEqual(display_questions(self.cfg,'f','abc')[1]['options'][-1]['value'],'dont_remember')
        with self.assertRaises(ValueError):load_config('official')
    def test_450_concurrent(self):
        def run(i):self.start(i);return self.finish(i)
        with ThreadPoolExecutor(max_workers=20) as pool:people=list(pool.map(run,range(1,451)))
        self.assertEqual(len({p['id'] for p in people}),450)
        for cell in CELLS:self.assertEqual(sum(p['cell']==cell and p['quota_status']=='primary' for p in people),75)
        self.assertEqual(self.start(999)['stage'],'closed')
    def test_reserved_expired_late_and_isolation(self):
        with self.db.db(write=True) as c:c.execute('UPDATE v40_quota SET target_per_cell=1 WHERE phase=%s',('demo',))
        old=self.start(1);self.start(2)
        with self.db.db(write=True) as c:c.execute('UPDATE v40_participants SET reservation_expires_at=%s WHERE id=%s',(now()-timedelta(seconds=1),old['id']))
        with ThreadPoolExecutor(max_workers=4) as pool:people=list(pool.map(self.start,range(3,8)))
        self.assertEqual(len({p['cell'] for p in people}),5)
        # One old cell is now reassigned, so late old participant becomes additional.
        self.assertTrue(old['cell'] in {p['cell'] for p in people})
        self.assertEqual(self.finish(1)['quota_status'],'additional')
        p=self.start(100,'pilot');self.assertEqual(p['study_phase'],'pilot')
        self.assertEqual(exports.snapshot(self.study,'pilot')[3][0]['respondent_id'],p['id'])
    def test_screening_withdraw_and_resume(self):
        t=self.token(1);self.study.consent('demo',t,{'A1':'yes'})
        p,_=self.study.advance('demo',t,'b_age',{'AGE':'under18'});self.assertEqual(p['stage'],'screenout');self.assertIsNone(p['cell'])
        t=self.token(2);p=self.start(2)
        p2,_=self.study.advance('demo',t,'c',{});self.assertEqual(p['cell'],p2['cell'])
        with self.assertRaises(SurveyError):self.study.video_complete('demo',t,{'watched':4,'coverage':.4,'duration':10,'ended':True})
        self.study.withdraw('demo',t);self.assertIsNone(self.study.get('demo',t)[0])
    def test_export(self):
        p=self.start(1);p=self.finish(1);cfg=self.cfg
        q,c,headers,rows,configs=exports.snapshot(self.study,'demo');r=rows[0]
        self.assertEqual(r['DISCLOSE'],int(p['cell'].endswith('_A')))
        self.assertEqual(r['BR1_correct'],1);self.assertEqual(r['BA1'],7);self.assertEqual(r['quality_flags'],'')
        self.assertNotIn('token_hash',headers)
        self.assertTrue(brand_ok('Net Viet','Nét Việt'));self.assertTrue(brand_ok('LX A84','LX'))
        self.assertEqual(exports.safe('=SUM(1,2)'),"'=SUM(1,2)")
        wb=load_workbook(io.BytesIO(exports.workbook_bytes(headers,rows,configs,'demo',c,q['target_per_cell'])))
        self.assertEqual(wb.sheetnames,['Responses','Demographics','Quality Flags','Codebook','Summary'])
        self.assertEqual(wb['Responses'].cell(2,headers.index('BA1')+1).value,7)
    def test_api_and_range(self):
        app=create_app(self.s);client=TestClient(app,raise_server_exceptions=False);headers={'X-Survey-Request':'1'}
        self.assertEqual(client.get('/admin').status_code,401)
        self.assertEqual(client.get('/api/admin/demo').status_code,401)
        self.assertEqual(client.get('/api/admin/demo',auth=('admin',self.s.admin_password)).status_code,200)
        self.assertEqual(client.get('/assets/'+next(iter(self.cfg['stimuli']['nord']['files'].values()))).status_code,404)
        self.assertEqual(client.get('/web/admin.html').status_code,404)
        self.assertEqual(client.get('/api/state').json()['stage'],'consent')
        self.assertEqual(client.post('/api/step',json={'stage':'consent','data':{'A1':'yes'}}).status_code,403)
        def step(st,d):
            r=client.post('/api/step',json={'stage':st,'data':d},headers=headers)
            self.assertEqual(r.status_code,200,r.text);return r.json()
        step('consent',{'A1':'yes'})
        for st in ('b_age','b_rest','c'):res=step(st,self.values(st))
        self.assertEqual(res['stage'],'video');self.assertNotIn('cell',res);self.assertNotIn('brand',res)
        self.assertEqual(client.get('/api/state').json(),res)
        r=client.get('/api/video',headers={'Range':'bytes=0-1023'});self.assertEqual(r.status_code,206);self.assertEqual(len(r.content),1024)
        with self.db.db(write=True) as c:c.execute('UPDATE v40_participants SET assigned_at=%s',(now()-timedelta(seconds=12),))
        res=step('video',{'watched':10,'coverage':1,'duration':10,'ended':True});self.assertEqual(res['stage'],'d1')
        self.assertEqual(client.get('/api/video').status_code,404)
        for st in ('d1','ba','ads','f','g','h'):res=step(st,self.values(st))
        self.assertEqual(res['stage'],'done')
        self.assertEqual(step('h',{})['stage'],'done')
        self.assertEqual(client.get('/api/state').json()['stage'],'done')
        self.assertEqual(client.get('/api/admin/demo/export/xlsx',auth=('admin',self.s.admin_password)).status_code,200)
        self.assertEqual(client.post('/api/withdraw',json={'confirm':True},headers=headers).json()['stage'],'withdrawn')
        self.assertEqual(client.get('/api/state').json()['stage'],'consent')
if __name__=='__main__':unittest.main()
