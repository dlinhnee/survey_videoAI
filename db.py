"""TLS-only connection, restricted to the isolated V3 schema."""
from contextlib import contextmanager

SCHEMA = 'ai_survey_streamlit_db'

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

@contextmanager
def db(*, write=False):
    import streamlit as st
    import mysql.connector
    import certifi
    s = st.secrets['database']
    if s['name'] != SCHEMA: raise RuntimeError('V3 requires its own database schema')
    conn = mysql.connector.connect(host=s['host'], port=int(s['port']), user=s['user'],
        password=s['password'], database=SCHEMA, ssl_ca=certifi.where(),
        ssl_verify_cert=True, ssl_verify_identity=True, charset='utf8mb4',
        autocommit=True, connection_timeout=10)
    try:
        c = DB(conn)
        if write:
            # Current reads after the phase row lock; avoid an old snapshot.
            c.execute('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED')
            c.execute("SET SESSION tidb_txn_mode = 'pessimistic'")
            c.execute('START TRANSACTION')
        else:
            # One consistent snapshot for exports across the related tables.
            c.execute('SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            c.execute('START TRANSACTION')
        yield c
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
