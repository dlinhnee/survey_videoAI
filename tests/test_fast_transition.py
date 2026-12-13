"""Regression tests for server-side committed snapshots. SQLite, not TiDB."""
import unittest
from contextlib import contextmanager
from unittest.mock import patch
import test_v3
import session_manager as sm

class TestCommittedSnapshots(unittest.TestCase):
    def setUp(self):
        self.fixture=test_v3.TestV3();self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
    def check(self, result, token):
        self.assertEqual(result,sm.get_session('demo',token))
        return result[0]
    def test_each_committed_stage(self):
        f=self.fixture;t=f.token(1)
        p=self.check(sm.consent('demo',t,f.rev,f.cfg,return_state=True),t)
        self.assertIsNone(p['condition'])
        p=self.check(sm.assign('demo',t,f.profile,return_state=True),t)
        self.assertIn(p['condition'],'AB')
        p=self.check(sm.video_complete('demo',t,{'watched':10,'coverage':1,'duration':10,'ended':True},return_state=True),t)
        self.assertIsNotNone(p['video_at']);self.assertIsNone(p['submitted_at'])
        p=self.check(sm.submit('demo',t,f.answers,'yes','4',return_state=True),t)
        self.assertIsNotNone(p['submitted_at']);self.assertEqual(p['quota_status'],'primary')
        self.check(sm.submit('demo',t,f.answers,'no','5',return_state=True),t)
    def test_failed_commit_never_returns_success(self):
        f=self.fixture;t=f.token(2)
        f.assign(2);sm.video_complete('demo',t,{'watched':10,'coverage':1,'duration':10,'ended':True})
        @contextmanager
        def failure(**kw):
            with f.db(**kw) as c:
                yield c
                raise RuntimeError('simulated failure before commit')
        with patch.object(sm,'db',failure):
            with self.assertRaises(RuntimeError):sm.submit('demo',t,f.answers,'no','4',return_state=True)
        self.assertIsNone(sm.get_session('demo',t)[0]['submitted_at'])
        self.check(sm.submit('demo',t,f.answers,'no','4',return_state=True),t)
