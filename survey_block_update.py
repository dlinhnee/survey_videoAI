"""Install persistent 1:1 permuted-block randomization in the existing MySQL survey."""
import os
import sys
import tempfile
from pathlib import Path

OLD = "secrets.choice(['A','B'])"
NEW = 'allocate_condition(c)'
MARKER = '# V1.2: persistent permuted-block allocation'
ANCHOR = "@app.post('/api/start')"
HELPER = '''# V1.2: persistent permuted-block allocation
def allocate_condition(c):
    # The row lock lasts until db() commits the participant INSERT.
    # A rollback also rolls back consumption of the allocation slot.
    row = c.one('SELECT remaining FROM randomization_state WHERE id=1 FOR UPDATE')
    if row is None:
        raise RuntimeError('Randomization state not initialized; run survey_block_update.py')
    remaining = row['remaining']
    if not isinstance(remaining, str) or any(g not in 'AB' for g in remaining):
        raise RuntimeError('Invalid randomization state')
    if not remaining:
        size = secrets.choice([4, 6, 8])
        block = ['A'] * (size // 2) + ['B'] * (size // 2)
        secrets.SystemRandom().shuffle(block)
        remaining = ''.join(block)
    group = remaining[0]
    c.execute('UPDATE randomization_state SET remaining=%s WHERE id=1', (remaining[1:],))
    return group

'''
DDL = '''CREATE TABLE IF NOT EXISTS randomization_state (
    id TINYINT UNSIGNED PRIMARY KEY,
    remaining VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin NOT NULL
) ENGINE=InnoDB'''
OLD_NOTE = 'Phân nhóm ngẫu nhiên 50/50 theo xác suất, không đảm bảo số lượng hai nhóm bằng nhau.'
NEW_NOTE = 'Phân nhóm ngẫu nhiên theo khối 1:1 (4, 6 hoặc 8 lượt) kể từ V1.2. Dữ liệu cũ và người bỏ cuộc có thể làm tổng số hai nhóm chênh lệch.'


def patch_source(src):
    if MARKER in src:
        if NEW not in src or OLD in src:
            raise ValueError('Existing allocation code is inconsistent; no changes made.')
    else:
        if src.count(OLD) != 1 or src.count(ANCHOR) != 1 or 'class Database:' not in src:
            raise ValueError('Unrecognized app.py; no changes made.')
        src = src.replace(OLD, NEW, 1).replace(ANCHOR, HELPER + ANCHOR, 1)
    return src.replace(OLD_NOTE, NEW_NOTE)


def main():
    root = Path.cwd()
    app = root / 'app.py'
    env = root / '.env'
    if not app.is_file() or not env.is_file() or not (root / 'static' / 'survey.js').is_file():
        sys.exit('Open ai_survey_mysql in Terminal first (app.py, .env and static/survey.js required).')
    original = app.read_text(encoding='utf-8')
    try:
        updated = patch_source(original)
        compile(updated, str(app), 'exec')
    except (ValueError, SyntaxError) as exc:
        sys.exit(str(exc))
    import mysql.connector
    from dotenv import load_dotenv
    load_dotenv(env)
    # No changes to the participants or answers tables.
    conn = mysql.connector.connect(host=os.getenv('DB_HOST','127.0.0.1'),
        port=int(os.getenv('DB_PORT','3306')), user=os.getenv('DB_USER','root'),
        password=os.getenv('DB_PASSWORD',''), database=os.getenv('DB_NAME','ai_survey_db'),
        charset='utf8mb4', autocommit=False, connection_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT id FROM participants LIMIT 1')
            cur.fetchall()
            cur.execute(DDL)
            cur.execute("INSERT INTO randomization_state (id,remaining) VALUES (1,'') ON DUPLICATE KEY UPDATE id=id")
            cur.execute('SELECT remaining FROM randomization_state WHERE id=1')
            row = cur.fetchone()
            if not row or not isinstance(row[0],str) or any(g not in 'AB' for g in row[0]):
                raise RuntimeError('Invalid randomization state; not overwriting it.')
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
    if original != updated:
        backup = root / 'app_before_v12.py.bak'
        if not backup.exists():
            backup.write_text(original, encoding='utf-8')
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=root, delete=False) as f:
            f.write(updated)
            tmp = Path(f.name)
        os.replace(tmp, app)
        print('Backup:', backup.name)
    print('V1.2 installed: random blocks of 4, 6 or 8; 1:1 within each block.')
    print('Existing participants and answers preserved. Existing allocation queue kept if rerun.')
    print('Restart: python app.py')

if __name__ == '__main__':
    main()
