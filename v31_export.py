"""Anonymous, phase-separated exports; numeric responses stay numeric in Excel."""
import csv,io,json
from db import db
from v31_session import stats,now
from v31_config import PHASES,all_questions
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter

META=['respondent_id','study_phase','config_revision','group','DISCLOSE','completed','stage','screenout_reason','quota_status','allocation_method','consent_at','assigned_at','video_at','submitted_at','watch_seconds','coverage','elapsed_seconds','quality_flags']
QUALITY={'not_submitted':'Chưa nộp','screenout':'Không thuộc đối tượng','ATT1_fail':'Không nhận diện đúng sản phẩm','ATT2_fail':'Không chọn Không đồng ý (2)','MC1_mismatch':'Nhận diện nhãn không phù hợp điều kiện','video_interrupted':'Người tham gia báo giật/gián đoạn','video_coverage':'Coverage thiếu/dưới 95%','missing_or_invalid':'Thiếu câu hỏi hoặc giá trị ngoài thang'}
def quality(p,a,cfg):
    if not p['submitted_at']:return ['screenout'] if p['stage']=='screenout' else ['not_submitted']
    out=[]
    if any(q['id']=='ATT1' for q in all_questions(cfg)) and a.get('ATT1')!='tumbler':out.append('ATT1_fail')
    if a.get('ATT2')!=2:out.append('ATT2_fail')
    if a.get('MC1')!=('ai' if p['condition']=='A' else 'none'):out.append('MC1_mismatch')
    if a.get('D1')=='interrupted':out.append('video_interrupted')
    if p['coverage'] is None or p['coverage']<.95:out.append('video_coverage')
    for q in all_questions(cfg):
        v=a.get(q['id'])
        if q['type']=='scale':ok=type(v)==int and q['min']<=v<=q['max']
        else:ok=v in {o['value'] for o in q['options']} and (not q.get('other_id') or v!='other' or bool(a.get(q['other_id'])))
        if not ok:out.append('missing_or_invalid');break
    return out
def snapshot(phase):
    if phase not in PHASES:raise ValueError('Invalid phase')
    with db() as c:
        t=now();q=c.one('SELECT * FROM v31_quota WHERE phase=%s',(phase,))
        if q is None:raise ValueError('Missing quota')
        counts=stats(c,phase,t)
        people=c.execute('SELECT id,study_phase,config_revision,stage,answers_json,`condition`,consent_at,assigned_at,video_at,submitted_at,allocation_method,quota_status,screenout_reason,watch_seconds,coverage FROM v31_participants WHERE study_phase=%s ORDER BY consent_at,id',(phase,))
        configs={r['revision']:json.loads(r['config_json']) for r in c.execute('SELECT revision,config_json FROM v31_configurations')}
    keys=[]
    for cfg in configs.values():
        for item in all_questions(cfg):
            for k in [item['id'],item.get('other_id')]:
                if k and k not in keys:keys.append(k)
    # Empty database uses the current local questionnaire header.
    if not keys:
        from v31_config import ROOT
        cfg=json.loads((ROOT/'questionnaire_v31.json').read_text())
        for item in all_questions(cfg):
            keys.append(item['id'])
            if item.get('other_id'):keys.append(item['other_id'])
    headers=META+keys
    rows=[]
    for p in people:
        a=json.loads(p['answers_json']);g=p['condition'];cfg=configs[p['config_revision']]
        row={k:p.get(k) for k in META}
        row.update(respondent_id=p['id'],group=g,DISCLOSE=None if not g else int(g=='A'),completed=int(bool(p['submitted_at'])),elapsed_seconds=(p['submitted_at']-p['consent_at']).total_seconds() if p['submitted_at'] else None,quality_flags=';'.join(quality(p,a,cfg)))
        row.update({k:a.get(k) for k in keys});rows.append(row)
    return q,counts,headers,rows,configs
def safe(v):
    if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r','\n')):return "'"+v
    return v
def csv_text(headers,rows):
    out=io.StringIO();w=csv.DictWriter(out,fieldnames=headers);w.writeheader();w.writerows({k:safe(r.get(k)) for k in headers} for r in rows);return '\ufeff'+out.getvalue()
def add_table(wb,name,headers,rows):
    ws=wb.create_sheet(name);ws.append(headers)
    for row in rows:
        ws.append(row)
        for cell in ws[ws.max_row]:
            if isinstance(cell.value,str):cell.data_type='s'
    ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
    for cell in ws[1]:
        cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='17685F');cell.alignment=Alignment(wrap_text=True,vertical='center')
    for j,h in enumerate(headers,1):ws.column_dimensions[get_column_letter(j)].width=min(60,max(15,len(h)+3))
    return ws
def workbook_bytes(headers,rows,configs,phase,counts):
    wb=Workbook();wb.remove(wb.active)
    add_table(wb,'Responses',headers,[[r.get(k) for k in headers] for r in rows])
    qs=['AGE','SMFREQ','S4','C1','C1_OTHER','G1','G2','G3','G3_OTHER','G4','G5','G6']
    meta=['respondent_id','study_phase','config_revision','group','DISCLOSE','completed']
    add_table(wb,'Demographics',meta+qs,[[r.get(k) for k in meta+qs] for r in rows])
    flag=meta+['stage','D1']+(['ATT1'] if 'ATT1' in headers else [])+['ATT2','MC1','MC2','watch_seconds','coverage','quality_flags']
    add_table(wb,'Quality Flags',flag,[[r.get(k) for k in flag] for r in rows if r['quality_flags']])
    if not configs:
        from v31_config import ROOT
        configs={'current-unregistered':json.loads((ROOT/'questionnaire_v31.json').read_text())}
    codes=[]
    for rev,cfg in sorted(configs.items()):
        for q in all_questions(cfg):
            code=('1–'+str(q['max'])+(' | '+q['left']+' → '+q['right'] if 'left' in q else '')) if q['type']=='scale' else '; '.join(o['value']+' = '+o['label'] for o in q['options'])
            codes.append([rev,q['id'],q['text'],q['type'],code])
            if q.get('other_id'):codes.append([rev,q['other_id'],'Ghi rõ lựa chọn Khác','text','Không thu dữ liệu định danh'])
        for g,p in cfg['video_files'].items():codes.append([rev,'video_'+g,'Tệp kích thích','configuration',p])
    codes.extend([['','DISCLOSE','Điều kiện thực nghiệm','binary','1 = A có nhãn, 0 = B không nhãn'],['','GS','Điểm thô GS1–GS9','note','Điểm cao = tin quảng cáo; nếu cần điểm hoài nghi đảo 6 − điểm gốc. ATT2 không thuộc thang GS.'],['','BA','Điểm thô BA1–BA5','note','1 = đánh giá tiêu cực; 7 = đánh giá tích cực về sản phẩm.'],['','quality_flags','Cờ kiểm tra','note','Không tự động loại mẫu. Không gộp các revision khác nhau.']]+[['',k,v,'flag',''] for k,v in QUALITY.items()])
    ws=add_table(wb,'Codebook',['config_revision','field','description','type','coding'],codes)
    ws.column_dimensions['C'].width=62;ws.column_dimensions['E'].width=86
    for row in ws.iter_rows(min_row=2):
        for cell in row:cell.alignment=Alignment(wrap_text=True,vertical='top')
        ws.row_dimensions[row[0].row].height=48
    add_table(wb,'Summary',['phase','group','assigned','completed','primary','additional','reserved','expired','screened_out'],[[phase,g,counts[g]['assigned'],counts[g]['completed'],counts[g]['primary'],counts[g]['extra'],counts[g]['reserved'],counts[g]['expired'],None] for g in 'AB']+[[phase,'unassigned',0,0,0,0,0,0,sum(r['stage']=='screenout' for r in rows)]])
    out=io.BytesIO();wb.save(out);return out.getvalue()
