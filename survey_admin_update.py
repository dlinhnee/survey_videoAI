"""Survey V1.1: install the local admin dashboard without changing database or survey files."""
from pathlib import Path
from getpass import getpass
import os
import sys
import tempfile
from dotenv import dotenv_values

OLD = "security = HTTPBasic(auto_error=False)\n@app.get('/admin/export')\ndef admin_export(credentials: HTTPBasicCredentials | None = Depends(security)):\n    password = os.getenv('ADMIN_PASSWORD')\n    if not password:\n        raise HTTPException(404)\n    if not credentials or credentials.username != 'admin' or not secrets.compare_digest(credentials.password.encode(), password.encode()):\n        raise HTTPException(401, 'Unauthorized', headers={'WWW-Authenticate':'Basic'})\n    return StreamingResponse(iter([csv_text()]), media_type='text/csv; charset=utf-8',\n                             headers={'Content-Disposition':'attachment; filename=survey_responses.csv'})\n\n"
NEW = 'security = HTTPBasic(auto_error=False)\n\ndef require_admin(request: Request, credentials: HTTPBasicCredentials | None = Depends(security)):\n    # Local development only. Revisit access controls and HTTPS before public deployment.\n    if request.client is None or request.client.host not in (\'127.0.0.1\', \'::1\', \'localhost\'):\n        raise HTTPException(403, \'Admin is available from the local computer only.\')\n    password = os.getenv(\'ADMIN_PASSWORD\')\n    if not password:\n        raise HTTPException(404, \'Admin password is not configured.\')\n    if not credentials or credentials.username != \'admin\' or not secrets.compare_digest(credentials.password.encode(), password.encode()):\n        raise HTTPException(401, \'Unauthorized\', headers={\'WWW-Authenticate\':\'Basic realm="Survey Admin"\'})\n\n@app.get(\'/admin/export\', dependencies=[Depends(require_admin)])\ndef admin_export():\n    return StreamingResponse(iter([csv_text()]), media_type=\'text/csv; charset=utf-8\',\n                             headers={\'Content-Disposition\':\'attachment; filename=survey_responses.csv\'})\n\n@app.get(\'/admin\', dependencies=[Depends(require_admin)])\ndef admin_dashboard():\n    from html import escape\n    from fastapi.responses import HTMLResponse\n    with db() as c:\n        people = c.execute(\'SELECT id, `condition`, consent_at, video_at, watch_seconds, coverage, submitted_at, manipulation FROM participants ORDER BY consent_at DESC,id DESC\')\n        answers = c.execute(\'SELECT participant_id,item,score FROM answers\')\n    scores = {}\n    for a in answers:\n        scores.setdefault(a[\'participant_id\'], {})[a[\'item\']] = a[\'score\']\n    completed = [p for p in people if p[\'submitted_at\'] is not None]\n    total = len(people)\n    n = len(completed)\n    def esc(value):\n        return escape(str(value)) if value is not None else \'—\'\n    def pct(num, den):\n        return f\'{100*num/den:.1f}%\' if den else \'—\'\n    def mean(values):\n        return f\'{sum(values)/len(values):.2f}\' if values else \'—\'\n    def construct(p, prefix):\n        keys = [k for k in KEYS if k.startswith(prefix)]\n        s = scores.get(p[\'id\'], {})\n        return mean([s[k] for k in keys]) if keys and all(k in s for k in keys) else \'—\'\n    watched = [p[\'watch_seconds\'] for p in completed if p[\'watch_seconds\'] is not None]\n    cards = \'\'.join(f\'<div class="metric"><small>{label}</small><strong>{value}</strong></div>\' for label,value in [\n        (\'Tổng lượt đồng ý\',total),(\'Đã gửi khảo sát\',n),(\'Tỷ lệ hoàn thành\',pct(n,total)),(\'Phát video TB (giây)\',mean(watched))])\n    group_rows = []\n    for group, label, expected in [(\'A\',\'Có nhãn AI\',\'yes\'),(\'B\',\'Không có nhãn AI\',\'no\')]:\n        started = [p for p in people if p[\'condition\']==group]\n        done = [p for p in completed if p[\'condition\']==group]\n        counts = [sum(p[\'manipulation\']==v for p in done) for v in (\'yes\',\'no\',\'unsure\')]\n        correct = sum(p[\'manipulation\']==expected for p in done)\n        share = 100*len(started)/total if total else 0\n        group_rows.append(f\'<tr><td><b>{group}</b> · {label}</td><td>{len(started)}<div class="bar"><i style="width:{share:.2f}%"></i></div></td><td>{len(done)}</td><td>{pct(len(done),len(started))}</td><td>{counts[0]} / {counts[1]} / {counts[2]}</td><td>{pct(correct,len(done))}</td></tr>\')\n    detail_rows = []\n    for p in people[:100]:\n        row_scores = scores.get(p[\'id\'], {})\n        status = \'Đã gửi\' if p[\'submitted_at\'] else (\'Đã xem video\' if p[\'video_at\'] else \'Chưa xem xong\')\n        cells = [p[\'id\'],p[\'condition\'],status,p[\'consent_at\'],p[\'submitted_at\'],p[\'watch_seconds\'],\n                 pct(p[\'coverage\'],1) if p[\'coverage\'] is not None else \'—\',p[\'manipulation\'],\n                 *[row_scores.get(k) for k in KEYS],construct(p,\'AS\'),construct(p,\'BA\')]\n        detail_rows.append(\'<tr>\'+\'\'.join(f\'<td>{esc(v)}</td>\' for v in cells)+\'</tr>\')\n    headers = [\'Respondent ID\',\'Nhóm\',\'Trạng thái\',\'Đồng ý (UTC)\',\'Gửi (UTC)\',\'Giây phát\',\'Coverage\',\'Nhận thấy nhãn\',*KEYS,\'AS mean*\',\'BA mean*\']\n    head = \'\'.join(f\'<th>{esc(h)}</th>\' for h in headers)\n    details = \'\'.join(detail_rows) or f\'<tr><td colspan="{len(headers)}">Chưa có dữ liệu.</td></tr>\'\n    html = \'\'\'<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Research Admin</title><style>\n    *{box-sizing:border-box}body{margin:0;background:#f3f6f8;color:#183442;font:15px/1.5 system-ui,sans-serif}main{max-width:1240px;margin:auto;padding:28px 18px 56px}header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:16px;margin-bottom:20px}h1{font-size:clamp(25px,4vw,36px);line-height:1.2;margin:4px 0}h2{font-size:19px;margin:0 0 14px}p{margin:8px 0;color:#536775}small{color:#536775}.eyebrow{font-size:12px;letter-spacing:2px;font-weight:700;color:#17685f}.actions{display:flex;flex-wrap:wrap;gap:8px}a{color:#17685f}.btn{border:1px solid #17685f;border-radius:8px;padding:10px 14px;text-decoration:none;font-weight:650;background:white}.primary{background:#17685f;color:white}.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:16px 0}.metric,section{background:white;border:1px solid #dce5e8;border-radius:12px;padding:18px}.metric strong{display:block;font-size:30px;line-height:1.4;font-variant-numeric:tabular-nums}section{margin-top:16px}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}td,th{text-align:left;border-bottom:1px solid #e5ecee;padding:11px 10px;white-space:nowrap}th{background:#edf3f4;color:#405865}.bar{width:90px;height:6px;background:#e5ecee;margin-top:5px;border-radius:3px;overflow:hidden}.bar i{display:block;background:#17685f;height:100%}.note{font-size:12px;color:#536775}.warn{border-left:3px solid #bd8b2f;padding-left:12px}@media(max-width:720px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.metric,section{padding:13px}main{padding:18px 12px}.metric strong{font-size:25px}}\n    </style></head><body><main><header><div><div class="eyebrow">RESEARCH ADMIN · V1.1</div><h1>Quản lý khảo sát thực nghiệm</h1><p>AI Disclosure · Advertising Skepticism · Brand Attitude</p></div><nav class="actions"><a class="btn" href="/admin">Làm mới</a><a class="btn primary" href="/admin/export">Tải CSV</a><a class="btn" href="/">Mở khảo sát</a></nav></header><p class="warn">Bản thử nghiệm: dữ liệu pilot và dữ liệu demo chưa được tách riêng. Không dùng trực tiếp cho phân tích chính thức.</p>\'\'\'\n    html += f\'<div class="metrics">{cards}</div><section><h2>Phân nhóm thực nghiệm</h2><div class="scroll"><table><thead><tr><th>Nhóm</th><th>Đã phân</th><th>Đã gửi</th><th>Hoàn thành</th><th>Check: Có / Không / Không chắc</th><th>Check đúng kỳ vọng</th></tr></thead><tbody>{"".join(group_rows)}</tbody></table></div><p class="note">Phân nhóm ngẫu nhiên 50/50 theo xác suất, không đảm bảo số lượng hai nhóm bằng nhau. Manipulation check chỉ mang tính theo dõi, không tự động loại mẫu.</p></section>\'\n    html += f\'<section><h2>Dữ liệu người tham gia</h2><p>Hiển thị {min(total,100)} / {total} lượt gần nhất. CSV chứa toàn bộ lượt, bao gồm lượt chưa hoàn thành.</p><div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{details}</tbody></table></div><p class="note">* Điểm trung bình AS/BA chỉ là trung bình thô các item demo, chưa phải thang đo kiểm định. Dữ liệu phát video do trình duyệt báo cáo, không chứng minh mức độ chú ý. Thời gian lưu theo UTC.</p></section></main></body></html>\'\n    return HTMLResponse(html)\n\n'

def main():
    root = Path.cwd()
    app = root / 'app.py'
    env = root / '.env'
    if not app.is_file() or not (root / 'static' / 'index.html').is_file() or not env.is_file():
        sys.exit('Open the existing ai_survey_mysql project in Terminal first (app.py, static and .env required).')
    src = app.read_text(encoding='utf-8')
    if NEW in src:
        print('Dashboard code already installed.')
        updated = src
    elif src.count(OLD) == 1:
        updated = src.replace(OLD, NEW, 1)
    else:
        sys.exit('This app.py does not match the expected admin block. No files changed.')
    compile(updated, str(app), 'exec')
    config = dotenv_values(env)
    password = config.get('ADMIN_PASSWORD')
    if not password:
        print('Create a separate admin password (12+ ASCII letters, digits or -_). Input is hidden.')
        while True:
            password = getpass('New admin password: ')
            if len(password) < 12 or not password.isascii() or not all(c.isalnum() or c in '-_' for c in password):
                print('Use at least 12 letters, digits or -_.'); continue
            if getpass('Confirm admin password: ') != password:
                print('Passwords do not match.'); continue
            break
        with env.open('a', encoding='utf-8') as f:
            f.write('\nADMIN_PASSWORD=' + password + '\n')
    else:
        print('Existing ADMIN_PASSWORD kept.')
    os.chmod(env, 0o600)
    if updated != src:
        backup = root.parent / (root.name + '_app_v1.py.bak')
        if not backup.exists():
            with backup.open('x', encoding='utf-8') as f:
                f.write(src)
            print('Backup:', backup)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=root, delete=False) as f:
            f.write(updated)
            temp = Path(f.name)
        os.replace(temp, app)
    print('V1.1 installed. No MySQL tables or responses changed.')
    print('Restart: python app.py')
    print('Admin: http://localhost:8000/admin (username: admin)')

if __name__ == '__main__':
    main()
