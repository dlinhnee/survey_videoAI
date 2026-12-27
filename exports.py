"""Exports preserve raw responses, group identity, and non-exclusion quality flags."""
import csv,io,json
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter
from instrument import all_questions,CELLS
from settings import PHASES
from study import stats,now,brand_ok

META=['respondent_id','study_phase','config_revision','cell','product_category','brand','group','DISCLOSE','completed','stage','screenout_reason','quota_status','allocation_method','consent_at','assigned_at','video_at','submitted_at','watch_seconds','coverage','elapsed_seconds','BR1_correct','quality_flags']
QUALITY={'not_submitted':'Chưa nộp','screenout':'Không thuộc đối tượng','ATT2_fail':'Không chọn Không đồng ý (2)','BR1_mismatch':'Không nhớ/khác thương hiệu (cần xem xét câu trả lời thô)','MC1_mismatch':'Nhận diện nhãn không phù hợp điều kiện','video_interrupted':'Người tham gia báo giật/gián đoạn','video_coverage':'Coverage thiếu/dưới 95%','missing_or_invalid':'Thiếu câu hỏi hoặc giá trị ngoài thang'}
def quality(p,a,cfg):
    if not p['submitted_at']:return ['screenout'] if p['stage']=='screenout' else ['not_submitted']
    product,group=p['cell'].rsplit('_',1);out=[]
    if a.get('ATT2')!=2:out.append('ATT2_fail')
    if not brand_ok(a.get('BR1'),cfg['stimuli'][product]['brand']):out.append('BR1_mismatch')
    if a.get('MC1')!=('ai' if group=='A' else 'none'):out.append('MC1_mismatch')
    if a.get('D1')=='interrupted':out.append('video_interrupted')
    if p['coverage'] is None or p['coverage']<.95:out.append('video_coverage')
    for q in all_questions(cfg):
        v=a.get(q['id'])
        if q['type']=='scale':ok=type(v)==int and q['min']<=v<=q['max']
        elif q['type']=='text':ok=isinstance(v,str) and bool(v.strip())
        else:ok=v in {o['value'] for o in q['options']} and (not q.get('other_id') or v!='other' or bool(a.get(q['other_id'])))
        if not ok:out.append('missing_or_invalid');break
    return out
def snapshot(study,phase):
    if phase not in PHASES:raise ValueError('Invalid phase')
    with study.database.db() as c:
        q=c.one('SELECT * FROM v40_quota WHERE phase=%s',(phase,))
        if not q:raise ValueError('Missing quota')
        counts=stats(c,phase,now())
        people=c.execute('SELECT id,study_phase,config_revision,stage,answers_json,cell,consent_at,assigned_at,video_at,submitted_at,allocation_method,quota_status,screenout_reason,watch_seconds,coverage FROM v40_participants WHERE study_phase=%s ORDER BY consent_at,id',(phase,))
        configs={r['revision']:json.loads(r['config_json']) for r in c.execute('SELECT revision,config_json FROM v40_configurations WHERE revision IN (SELECT DISTINCT config_revision FROM v40_participants WHERE study_phase=%s)',(phase,))}
    keys=[]
    for cfg in (configs or {study.revision:study.config}).values():
        for item in all_questions(cfg):
            for k in [item['id'],item.get('other_id')]:
                if k and k not in keys:keys.append(k)
    headers=META+keys; rows=[]
    for p in people:
        a=json.loads(p['answers_json']);cfg=configs[p['config_revision']]
        product,g=p['cell'].rsplit('_',1) if p['cell'] else (None,None)
        brand=cfg['stimuli'][product]['brand'] if product else None
        row={k:p.get(k) for k in META}
        row.update(respondent_id=p['id'],group=g,brand=brand,product_category=product,DISCLOSE=None if not g else int(g=='A'),completed=int(bool(p['submitted_at'])),elapsed_seconds=(p['submitted_at']-p['consent_at']).total_seconds() if p['submitted_at'] else None,BR1_correct=int(brand_ok(a['BR1'],brand)) if brand and 'BR1' in a else None,quality_flags=';'.join(quality(p,a,cfg)))
        row.update({k:a.get(k) for k in keys});rows.append(row)
    return q,counts,headers,rows,configs or {study.revision:study.config}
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

def workbook_bytes(headers,rows,configs,phase,counts,target):
    wb=Workbook();wb.remove(wb.active)
    add_table(wb,'Responses',headers,[[r.get(k) for k in headers] for r in rows])
    meta=['respondent_id','study_phase','config_revision','cell','product_category','brand','group','DISCLOSE','completed']
    qs=['AGE','SMFREQ','S4','C1','C1_OTHER','G1','G2','G3','G3_OTHER','G4','G5','G6']
    add_table(wb,'Demographics',meta+qs,[[r.get(k) for k in meta+qs] for r in rows])
    flag=meta+['stage','D1','ATT2','BR1','BR1_correct','MC1','MC2','watch_seconds','coverage','quality_flags']
    add_table(wb,'Quality Flags',flag,[[r.get(k) for k in flag] for r in rows if r['quality_flags']])
    codes=[]
    for rev,cfg in sorted(configs.items()):
        for q in all_questions(cfg):
            if q['type']=='scale':coding='1–'+str(q['max'])+(' | '+q['left']+' → '+q['right'] if 'left' in q else '')
            elif q['type']=='text':coding='Text tự do (không nhớ được phép)'
            else:coding='; '.join(o['value']+' = '+o['label'] for o in q['options'])
            codes.append([rev,q['id'],q['text'],q['type'],coding])
            if q.get('other_id'):codes.append([rev,q['other_id'],'Ghi rõ lựa chọn Khác','text','Không thu dữ liệu định danh'])
        for p,v in cfg['stimuli'].items():
            for g,f in v['files'].items():codes.append([rev,'video_'+p+'_'+g,v['brand']+' · '+v['product'],'configuration',f])
    codes.extend([['','DISCLOSE','Điều kiện thực nghiệm','binary','1 = A có nhãn, 0 = B không nhãn'],['','GS','Điểm thô GS1–GS9','note','Điểm cao = tin quảng cáo; nếu cần điểm hoài nghi đảo 6 − điểm gốc. ATT2 không thuộc GS.'],['','BA','Điểm thô BA1–BA5','note','1 = tiêu cực; 7 = tích cực về thương hiệu.'],['','BR1_correct','Nhớ thương hiệu','binary','1 = trùng tên (bỏ dấu/viết hoa/khoảng trắng, LX A84 được chấp nhận); 0 = không trùng. Kiểm tra thủ công câu gần đúng.'],['','quality_flags','Cờ kiểm tra','note','Không tự động loại mẫu; không gộp revision khác nhau.']]+[['',k,v,'flag',''] for k,v in QUALITY.items()])
    ws=add_table(wb,'Codebook',['config_revision','field','description','type','coding'],codes)
    ws.column_dimensions['C'].width=62;ws.column_dimensions['E'].width=86
    for row in ws.iter_rows(min_row=2):
        for cell in row:cell.alignment=Alignment(wrap_text=True,vertical='top')
        ws.row_dimensions[row[0].row].height=48
    add_table(wb,'Summary',['phase','cell','target','assigned','completed','primary','additional','reserved','expired','screened_out'],[[phase,k,target,*[counts[k][x] for x in ('assigned','completed','primary','extra','reserved','expired')],None] for k in CELLS]+[[phase,'unassigned',0,0,0,0,0,0,0,sum(r['stage']=='screenout' for r in rows)]])
    out=io.BytesIO();wb.save(out);return out.getvalue()
