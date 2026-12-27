"""SQLite for local demo; TLS-verified TiDB with bounded reusable connections."""
from contextlib import contextmanager,suppress
from threading import BoundedSemaphore,Lock
from time import monotonic
from datetime import datetime
import sqlite3

sqlite3.register_adapter(datetime,lambda d:d.isoformat(' '))
sqlite3.register_converter('DATETIME',lambda b:datetime.fromisoformat(b.decode()))

SQLITE_SCHEMA="""
CREATE TABLE IF NOT EXISTS v40_quota(phase TEXT PRIMARY KEY,target_per_cell INT NOT NULL,remaining TEXT NOT NULL DEFAULT '',frozen_revision TEXT);
CREATE TABLE IF NOT EXISTS v40_configurations(revision TEXT PRIMARY KEY,config_json TEXT NOT NULL,created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS v40_participants(id TEXT PRIMARY KEY, token_hash TEXT NOT NULL,study_phase TEXT NOT NULL,config_revision TEXT NOT NULL,stage TEXT NOT NULL,answers_json TEXT NOT NULL,cell TEXT,consent_at DATETIME NOT NULL,assigned_at DATETIME,video_at DATETIME,submitted_at DATETIME,last_activity_at DATETIME NOT NULL,reservation_expires_at DATETIME,allocation_method TEXT,quota_status TEXT,screenout_reason TEXT,watch_seconds REAL,coverage REAL,UNIQUE(study_phase,token_hash));
CREATE INDEX IF NOT EXISTS ix_v40_quota ON v40_participants(study_phase,cell,quota_status,reservation_expires_at);
"""
class Query:
    def __init__(self,conn,mode):self.conn=conn;self.mode=mode
    def execute(self,sql,args=()):
        if self.mode=='sqlite':
            sql=sql.replace(' FOR UPDATE','').replace('%s','?').replace(' ON DUPLICATE KEY UPDATE revision=revision',' ON CONFLICT(revision) DO NOTHING')
            r=self.conn.execute(sql,args)
            return [dict(x) for x in r.fetchall()] if r.description else []
        with self.conn.cursor(dictionary=True,buffered=True) as c:
            c.execute(sql,args)
            return c.fetchall() if c.with_rows else []
    def one(self,sql,args=()):
        rows=self.execute(sql,args);return rows[0] if rows else None

class Database:
    def __init__(self,settings):
        self.s=settings;self.idle=[];self.lock=Lock();self.slots=BoundedSemaphore(8)
        if settings.mode=='sqlite':
            settings.sqlite_path.parent.mkdir(parents=True,exist_ok=True)
            with sqlite3.connect(settings.sqlite_path,timeout=30) as c:
                c.execute('PRAGMA journal_mode=WAL')
                c.executescript(SQLITE_SCHEMA)
                c.executemany('INSERT OR IGNORE INTO v40_quota(phase,target_per_cell) VALUES (?,?)',[(p,settings.target_per_cell) for p in ('demo','pilot','official')])
    def _get(self,mode):
        import mysql.connector,certifi
        with self.lock:item=self.idle.pop() if self.idle else None
        if item:
            c,t,previous_mode=item
            try:
                if monotonic()-t>120:raise RuntimeError('retire idle')
                if monotonic()-t>25:c.ping(reconnect=False,attempts=1,delay=0)
                if previous_mode!=mode:Query(c,"tidb").execute("SET SESSION TRANSACTION ISOLATION LEVEL "+mode)
                return c
            except Exception:
                with suppress(Exception):c.close()
        s=self.s.database
        c=mysql.connector.connect(host=s['host'],port=s['port'],user=s['user'],password=s['password'],database=s['name'],ssl_ca=certifi.where(),ssl_verify_cert=True,ssl_verify_identity=True,charset='utf8mb4',autocommit=True,connection_timeout=10)
        try:
            q=Query(c,'tidb');q.execute("SET SESSION tidb_txn_mode = 'pessimistic'");q.execute('SET SESSION TRANSACTION ISOLATION LEVEL '+mode)
        except BaseException:
            c.close();raise
        return c
    @contextmanager
    def db(self,write=False):
        if self.s.mode=='sqlite':
            c=sqlite3.connect(self.s.sqlite_path,timeout=30,detect_types=sqlite3.PARSE_DECLTYPES);c.row_factory=sqlite3.Row
            try:
                c.execute('BEGIN IMMEDIATE' if write else 'BEGIN');yield Query(c,'sqlite');c.commit()
            except BaseException:c.rollback();raise
            finally:c.close()
        else:
            if not self.slots.acquire(timeout=20):raise RuntimeError('database busy')
            c=None;ok=False;mode='READ COMMITTED' if write else 'REPEATABLE READ'
            try:
                # Reuse the connection's isolation setting where possible.
                c=self._get(mode);q=Query(c,'tidb')
                q.execute('START TRANSACTION');yield q;c.commit();ok=True
            except BaseException:
                if c:
                    with suppress(Exception):c.rollback()
                raise
            finally:
                if c:
                    if ok:
                        with self.lock:self.idle.append((c,monotonic(),mode))
                    else:
                        with suppress(Exception):c.close()
                self.slots.release()
