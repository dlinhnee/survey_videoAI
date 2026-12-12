"""TLS-only V3 connections, with a small thread-safe idle connection pool."""
from contextlib import contextmanager, suppress
from threading import Lock
from time import monotonic

SCHEMA = 'ai_survey_streamlit_db'
MAX_IDLE = 6
IDLE_TTL = 120
_idle = []
_pool_lock = Lock()

class DB:
    def __init__(self, conn): self.conn = conn
    def execute(self, sql, args=()):
        with self.conn.cursor(dictionary=True, buffered=True) as cur:
            cur.execute(sql, args)
            return cur.fetchall() if cur.with_rows else []
    def one(self, sql, args=()):
        rows = self.execute(sql, args)
        return rows[0] if rows else None
    def many(self, sql, args):
        with self.conn.cursor() as cur: cur.executemany(sql, args)


def _close(conn):
    with suppress(Exception):
        conn.close()


def _checkout(mode):
    import streamlit as st
    import mysql.connector
    import certifi
    s = st.secrets['database']
    if s['name'] != SCHEMA: raise RuntimeError('V3 requires its own database schema')
    key = (s['host'], int(s['port']), s['user'], s['password'], SCHEMA)
    now = monotonic()
    retired = []
    conn = None
    # An idle connection belongs to only one borrower, and only one mode.
    # No database network calls while holding the pool lock.
    with _pool_lock:
        for i in range(len(_idle) - 1, -1, -1):
            k, m, released, c = _idle[i]
            if k != key or now - released > IDLE_TTL:
                retired.append(c)
                _idle.pop(i)
            elif conn is None and m == mode:
                conn = c
                _idle.pop(i)
    for c in retired: _close(c)
    if conn is not None:
        try:
            conn.ping(reconnect=False, attempts=1, delay=0)
            return key, conn, True
        except Exception:
            _close(conn)
    conn = mysql.connector.connect(host=key[0], port=key[1], user=key[2],
        password=key[3], database=SCHEMA, ssl_ca=certifi.where(),
        ssl_verify_cert=True, ssl_verify_identity=True, charset='utf8mb4',
        autocommit=True, connection_timeout=10)
    try:
        c = DB(conn)
        if mode == 'write':
            c.execute('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED')
            c.execute("SET SESSION tidb_txn_mode = 'pessimistic'")
        elif mode == 'snapshot':
            c.execute('SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ')
    except BaseException:
        _close(conn)
        raise
    return key, conn, False


def _release(key, mode, conn):
    retired = None
    with _pool_lock:
        if len(_idle) >= MAX_IDLE:
            retired = _idle.pop(0)[3]
        _idle.append((key, mode, monotonic(), conn))
    if retired is not None: _close(retired)


@contextmanager
def db(*, write=False, single_read=False):
    if write and single_read:
        raise ValueError('Single read cannot be used for writes')
    mode = 'write' if write else 'single' if single_read else 'snapshot'
    start = monotonic()
    key, conn, reused = _checkout(mode)
    committed = False
    try:
        c = DB(conn)
        if not single_read:
            c.execute('START TRANSACTION')
        yield c
        if not single_read:
            conn.commit()
        committed = True
    except BaseException:
        # Never reuse a failed connection, and never retry a write implicitly.
        with suppress(Exception): conn.rollback()
        raise
    finally:
        if committed:
            _release(key, mode, conn)
        else:
            _close(conn)
        print('[V3 PERF] mode=%s reused=%s ok=%s ms=%d' % (
            mode, reused, committed, (monotonic()-start)*1000), flush=True)
