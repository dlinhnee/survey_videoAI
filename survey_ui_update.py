"""V1.4 UI upgrade for the existing V1.3 MySQL survey. No database operations."""
from pathlib import Path
import os
import sys
import tempfile

MARKER = '/* V1.4: responsive academic interface */'
JS_MARKER = '// V1.4: answer progress and validation'
ADMIN_MARKER = '/* V1.4: admin table readability */'
CSS = r'''
/* V1.4: responsive academic interface */
:root{font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#243445;background:#f4f6f8;line-height:1.65;font-size:16px;--ink:#243445;--sub:#526171;--accent:#314b60;--line:#dce2e8;--paper:#fff}
body{min-height:100vh}.shell{max-width:850px;padding:36px 24px 32px}
header{gap:14px;margin-bottom:34px;padding-bottom:22px;border-bottom:1px solid var(--line)}
header strong{font-size:19px;letter-spacing:-.025em}header small{color:var(--sub);font-size:13px}.mark{background:var(--accent);border-radius:10px;flex-shrink:0}
.progress-label{font-weight:600;color:var(--sub);font-size:13px}.track{height:6px;background:#e0e5ea;margin-bottom:24px}#progress{background:var(--accent)}
.panel{border-color:var(--line);border-radius:16px;padding:clamp(22px,5vw,40px);box-shadow:0 8px 32px #24344508}
h1{font-size:clamp(24px,4vw,32px);letter-spacing:-.035em;line-height:1.3}h2{font-size:20px;line-height:1.4;margin:30px 0 10px}p{overflow-wrap:anywhere}.muted,footer,.watch-status{color:var(--sub)}
.notice{background:#f4f6f8;border:1px solid var(--line);padding:16px;border-radius:9px}.consent{background:#f8f9fb;padding:14px;border:1px solid var(--line);border-radius:9px;cursor:pointer}.consent input,.choice input{accent-color:var(--accent)}
.primary{background:var(--accent);border-radius:9px;min-height:50px;margin-top:24px;letter-spacing:.005em}.primary:not(:disabled):hover{background:#263e51}.primary:disabled{background:#e1e6eb;color:#566675}.primary:focus-visible,.link:focus-visible{outline:3px solid #647e99;outline-offset:3px}
/* Keep the existing video geometry, overlay text, position and contrast unchanged for both conditions. */
.player{margin-top:24px}.watch-status{min-height:24px}
fieldset{padding:0 0 20px;margin:24px 0 0;border-bottom:1px solid var(--line);scroll-margin-top:18px}legend{font-size:16px;font-weight:600;margin:0 0 2px}.scale{gap:8px;margin-top:14px}.scale span{min-height:48px;border:1px solid #aebbc7;border-radius:8px;background:white;font-weight:600;color:var(--ink)}.scale label:hover span{border-color:var(--accent);background:#f1f4f7}.scale input:checked+span{background:var(--accent);color:#fff;border-color:var(--accent)}.scale input:focus-visible+span{outline:3px solid #647e99;outline-offset:2px}.anchors{font-size:12px;color:var(--sub);margin-top:9px}
.choice{padding:10px 12px;border:1px solid var(--line);border-radius:8px;margin-top:8px;min-height:44px;cursor:pointer}.choice:has(input:checked){border-color:var(--accent);background:#f1f4f7}.choice input{flex-shrink:0;margin:0}
.demographic-select{font:inherit;color:var(--ink);border:1px solid #aebbc7;border-radius:8px;min-height:50px;background:#fff;padding:12px;margin-top:12px}.demographic-select:focus-visible{outline:3px solid #647e99;outline-offset:2px}
.answer-progress{margin:20px 0 8px;padding:14px;border:1px solid var(--line);border-radius:10px;background:#f8f9fb}.answer-progress-label{display:flex;justify-content:space-between;gap:8px;font-size:13px;font-weight:600;color:var(--sub);margin-bottom:8px}.answer-track{height:5px;background:#dfe5ea;border-radius:6px;overflow:hidden}.answer-fill{width:0;height:100%;background:var(--accent);transition:width .15s}
.form-section{border-bottom:1px solid var(--line);padding-bottom:9px;margin-top:28px}.field-missing legend{color:#9a342c}.field-missing .scale span,.field-missing .demographic-select,.field-missing .choice{border-color:#bd7972}.form-alert{font-size:14px;color:#932c25;background:#fff4f2;border:1px solid #eac9c4;border-radius:8px;padding:12px;margin-top:16px}.link{color:var(--accent);min-height:44px}footer{margin-top:24px}.success{background:#e8eef2;color:var(--accent)}
@media(max-width:600px){.shell{padding:20px 12px 24px}header{margin-bottom:24px;padding-bottom:16px}.panel{padding:20px 16px;border-radius:12px}.scale{gap:4px}.scale span{min-height:46px}.anchors{font-size:11px;gap:10px}.answer-progress{padding:11px}.primary{min-height:52px}.choice{min-height:48px}h2{font-size:18px}}
@media(max-width:350px){.shell{padding-left:8px;padding-right:8px}.panel{padding-left:12px;padding-right:12px}.scale{gap:3px}.scale span{border-radius:5px}}
@media(prefers-reduced-motion:reduce){#progress,.answer-fill{transition:none}}
'''
JS = r'''    // V1.4: answer progress and validation
    // Count answered fields only; keep original question order and submission contract.
    const fields=Array.from(form.querySelectorAll('fieldset'));
    const first=fields[0];
    const meter=document.createElement('div');meter.className='answer-progress';
    meter.innerHTML='<div class="answer-progress-label"><span>Tiến độ trả lời</span><span class="answer-count" aria-live="polite"></span></div><div class="answer-track" role="progressbar" aria-label="Câu hỏi đã trả lời" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><div class="answer-fill"></div></div>';
    form.insertBefore(meter,first);
    const section=document.createElement('h2');section.className='form-section';section.textContent='Phần 1 · Cảm nhận về quảng cáo';form.insertBefore(section,first);
    const manipulation=form.querySelector('input[name="manipulation"]');
    if(manipulation){const h=document.createElement('h2');h.className='form-section';h.textContent='Phần 2 · Thông tin về video';form.insertBefore(h,manipulation.closest('fieldset'));}
    if(heading){heading.textContent='Phần 3 · Thông tin chung';heading.classList.add('form-section');}
    const alertBox=document.createElement('p');alertBox.className='form-alert';alertBox.setAttribute('role','alert');alertBox.hidden=true;
    form.insertBefore(alertBox,submitButton);
    const answered=field=>Array.from(field.querySelectorAll('input:checked,select')).some(el=>Boolean(el.value));
    function updateProgress(){
      const count=fields.filter(answered).length;
      const percent=fields.length?Math.round(100*count/fields.length):0;
      meter.querySelector('.answer-count').textContent=count+' / '+fields.length+' câu';
      meter.querySelector('.answer-fill').style.width=percent+'%';
      meter.querySelector('.answer-track').setAttribute('aria-valuenow',percent);
      fields.forEach(field=>{if(answered(field))field.classList.remove('field-missing');});
      if(!alertBox.hidden){const remaining=fields.length-count;alertBox.hidden=remaining===0;alertBox.textContent='Vui lòng trả lời '+remaining+' câu còn thiếu trước khi gửi khảo sát.';}
    }
    form.addEventListener('change',updateProgress);
    // Native required validation still blocks incomplete submissions.
    form.addEventListener('invalid',()=>{fields.forEach(field=>field.classList.toggle('field-missing',!answered(field)));alertBox.hidden=false;updateProgress();},true);
    updateProgress();
'''
ADMIN_CSS = r'''/* V1.4: admin table readability */
    main{max-width:1440px}.scroll{border:1px solid #e5ecee;border-radius:8px;overscroll-behavior-x:contain}.scroll:focus-visible{outline:3px solid #647e99;outline-offset:2px}td,th{padding:9px 9px}tbody tr:nth-child(even){background:#f7f9fa}tbody tr:hover{background:#eef3f6}.detail-scroll{max-height:65vh;overflow:auto}.detail-scroll th{position:sticky;top:0;z-index:2}.detail-scroll th:first-child,.detail-scroll td:first-child{position:sticky;left:0;min-width:135px;max-width:150px;white-space:normal;overflow-wrap:anywhere;background:#fff;box-shadow:2px 0 3px #18344212;z-index:1}.detail-scroll th:first-child{background:#edf3f4;z-index:3}.detail-scroll tbody tr:nth-child(even) td:first-child{background:#f7f9fa}@media(max-width:600px){.detail-scroll th:first-child,.detail-scroll td:first-child{position:static;min-width:110px}.detail-scroll th:first-child{position:sticky;top:0}.detail-scroll{max-height:60vh}.metric strong{font-size:24px}}'''


def once(src, old, new):
    if src.count(old) != 1:
        raise ValueError('Unexpected source anchor: '+old[:90])
    return src.replace(old,new,1)


def prepare(root):
    names=['static/index.html','static/style.css','static/survey.js','app.py','.gitignore']
    original={name:(root/name).read_text(encoding='utf-8') for name in names}
    result=original.copy()
    app=original['app.py']; js=original['static/survey.js']
    if not all(x in app for x in ('def allocate_condition(c):','def admin_dashboard():','INSERT INTO demographics')) or '// V1.3: demographic questions' not in js:
        raise ValueError('V1.1–V1.3 must be installed before V1.4.')
    if JS_MARKER not in js:
        js=once(js,'    form.onsubmit=async e=>',JS+'    form.onsubmit=async e=>')
    result['static/survey.js']=js
    if MARKER not in original['static/style.css']:
        result['static/style.css'] += '\n'+CSS+'\n'
    html=original['static/index.html']
    for name in ('survey.js','style.css'):
        old=f'/static/{name}?v=1.3"'; new=f'/static/{name}?v=1.4"'
        if new not in html: html=once(html,old,new)
    result['static/index.html']=html
    if ADMIN_MARKER not in app:
        app=once(app,'    </style></head><body><main><header>', '    '+ADMIN_CSS+'\n    </style></head><body><main><header>')
        app=once(app,'RESEARCH ADMIN · V1.3','RESEARCH ADMIN · V1.4')
        app=once(app,'<div class="scroll"><table><thead><tr>{head}', '<p class="note">Cuộn ngang để xem các cột còn lại; mã người tham gia được giữ cố định trên màn hình rộng.</p><div class="scroll detail-scroll" tabindex="0" role="region" aria-label="Bảng dữ liệu người tham gia"><table><thead><tr>{head}')
    compile(app,str(root/'app.py'),'exec')
    result['app.py']=app
    if '.v14-backup-*/' not in original['.gitignore'].splitlines():
        result['.gitignore'] += '\n.v14-backup-*/\n'
    return original,result


def write_atomic(path, data):
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False) as f:
        f.write(data); tmp=Path(f.name)
    try: os.replace(tmp,path)
    finally: tmp.unlink(missing_ok=True)


def main():
    root=Path.cwd()
    try: original,updated=prepare(root)
    except (OSError,ValueError,SyntaxError) as e: sys.exit(f'No files changed: {e}')
    changed=[name for name in original if original[name]!=updated[name]]
    if changed:
        backup=Path(tempfile.mkdtemp(prefix='.v14-backup-',dir=root))
        for name in changed:
            dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(original[name],encoding='utf-8')
        done=[]
        try:
            for name in changed: write_atomic(root/name,updated[name]);done.append(name)
        except BaseException:
            for name in done: write_atomic(root/name,original[name])
            raise
        print('Backup:',backup.name)
    else: print('V1.4 already installed.')
    print('V1.4 installed: responsive UI, answer progress and Admin table layout.')
    print('No database, survey questions, allocation or response data changed.')
    print('Restart: python app.py')

if __name__=='__main__': main()
