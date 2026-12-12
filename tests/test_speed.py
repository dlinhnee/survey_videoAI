"""Pool tests with a fake connector; no remote database or secrets required."""
import sys, types, unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import db as module

class Cursor:
    with_rows = False
    def __init__(self, conn): self.conn = conn
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def execute(self, sql, args): self.conn.commands.append(sql)

class Connection:
    def __init__(self): self.commands=[]; self.closed=False; self.stale=False
    def cursor(self, **kwargs): return Cursor(self)
    def ping(self, **kwargs):
        assert kwargs['reconnect'] is False
        if self.stale: raise RuntimeError('stale')
        self.commands.append('PING')
    def commit(self): self.commands.append('COMMIT')
    def rollback(self): self.commands.append('ROLLBACK')
    def close(self): self.closed=True

class PoolTests(unittest.TestCase):
    def setUp(self):
        self.connections=[]
        self.secrets={'database':{'host':'example.invalid','port':4000,'user':'fake','password':'fake','name':module.SCHEMA}}
        def connect(**kw):
            assert kw['ssl_verify_cert'] and kw['ssl_verify_identity'] and kw['autocommit']
            c=Connection();self.connections.append(c);return c
        mysql=types.ModuleType('mysql'); mysql.connector=types.ModuleType('mysql.connector');mysql.connector.connect=connect
        self.patch=patch.dict(sys.modules,{'streamlit':types.SimpleNamespace(secrets=self.secrets),'mysql':mysql,'mysql.connector':mysql.connector,'certifi':types.SimpleNamespace(where=lambda:'fake-ca')});self.patch.start()
        module._idle.clear()
    def tearDown(self):
        for c in self.connections:c.close()
        module._idle.clear();self.patch.stop()
    def test_reuse_and_modes(self):
        with module.db(write=True) as c: first=c.conn
        with module.db(write=True) as c:self.assertIs(c.conn,first)
        self.assertEqual(first.commands.count('START TRANSACTION'),2)
        self.assertEqual(first.commands.count('COMMIT'),2)
        self.assertEqual(first.commands.count('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED'),1)
        with module.db(single_read=True) as c:single=c.conn;c.execute('SELECT 1')
        self.assertNotIn('START TRANSACTION',single.commands)
        self.assertNotIn('COMMIT',single.commands)
        with module.db() as c:snapshot=c.conn
        self.assertEqual(len(self.connections),3)
        self.assertIn('SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ',snapshot.commands)
    def test_failed_or_stale_discarded(self):
        with self.assertRaises(ValueError):
            with module.db(write=True) as c:failed=c.conn;raise ValueError('bad')
        self.assertTrue(failed.closed);self.assertIn('ROLLBACK',failed.commands)
        with module.db(write=True) as c:stale=c.conn
        stale.stale=True
        with module.db(write=True) as c:self.assertIsNot(c.conn,stale)
        self.assertTrue(stale.closed)
    def test_concurrent_exclusive_checkout(self):
        barrier=Barrier(8)
        def job(i):
            with module.db(single_read=True) as c:
                barrier.wait(timeout=5);return id(c.conn)
        with ThreadPoolExecutor(max_workers=8) as pool: ids=list(pool.map(job,range(8)))
        self.assertEqual(len(set(ids)),8)
        self.assertLessEqual(len(module._idle),module.MAX_IDLE)
    def test_changed_credentials_retire_idle(self):
        with module.db() as c:old=c.conn
        self.secrets['database']['password']='new-fake'
        with module.db() as c:self.assertIsNot(c.conn,old)
        self.assertTrue(old.closed)

if __name__=='__main__':unittest.main()
