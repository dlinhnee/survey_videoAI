"""V1.7: read-only Excel export using the existing version-aware CSV source."""
import csv
import io
import re
from collections import Counter
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

DEMO_FIELDS = ['birth_year','age_group','gender','education','occupation','ad_frequency','ai_familiarity']
META = {
    'respondent_id':'Anonymous session identifier (text)', 'group':'A = AI disclosure; B = no disclosure',
    'ai_disclosure':'1 = A; 0 = B', 'completed':'1 = submitted; 0 = not submitted',
    'consent_at':'Consent timestamp (UTC)', 'video_at':'Video completion timestamp (UTC)',
    'submitted_at':'Submission timestamp (UTC)', 'watch_seconds':'Browser-reported playback seconds',
    'coverage':'Browser-reported coverage, fraction 0–1', 'manipulation':'yes / no / unsure',
    'study_phase':'demo / pilot / official', 'elapsed_seconds':'Seconds from consent to submission, including breaks',
    'quality_flags':'Semicolon-separated review flags; not exclusion decisions',
    'config_revision':'Instrument revision; legacy-v15 is not verified historical stimulus',
    'birth_year':'Self-reported birth year (optional)', 'respondent_name':'Optional name or nickname (restricted export)', 'quota_status':'primary / additional; blank if incomplete', 'allocation_method':'block / quota_forced', 'session_status':'consented / reserved / expired / completed', 'age_group':'Estimated age category from birth year', 'gender':'Gender category code', 'education':'Education category code',
    'occupation':'Occupation category code', 'ad_frequency':'Online ad viewing frequency code',
    'ai_familiarity':'Self-reported AI familiarity, 1–7 or prefer_not',
}

def typed(k,v):
    if v is None or v=='': return None
    if k in ('ai_disclosure','completed','ai_familiarity','birth_year') or re.fullmatch(r'(AS|BA)[1-9][0-9]?',k):
        try: return int(v)
        except ValueError: return v
    if k in ('watch_seconds','coverage','elapsed_seconds'):
        try: return float(v)
        except ValueError: return v
    if k in ('consent_at','video_at','submitted_at','assigned_at','last_activity_at','reservation_expires_at'):
        try:
            d=datetime.fromisoformat(v)
            if d.tzinfo is None: return d
        except ValueError: pass
    return v

def add_table(wb,name,headers,rows):
    ws=wb.create_sheet(name)
    widths=[len(h)+2 for h in headers]
    for i,row in enumerate([headers,*rows],1):
        for j,value in enumerate(row,1):
            cell=ws.cell(i,j,value)
            if isinstance(value,str):
                # Force literal text even for configurable labels starting with '='.
                cell.data_type='s'
            if isinstance(value,datetime):cell.number_format='yyyy-mm-dd hh:mm:ss'
            if i==1:
                cell.font=Font(name='Calibri',bold=True,color='FFFFFF')
                cell.fill=PatternFill('solid',fgColor='244B60')
                cell.alignment=Alignment(vertical='center',wrap_text=True)
            else:
                cell.alignment=Alignment(vertical='top',wrap_text=True)
                if i%2==0:cell.fill=PatternFill('solid',fgColor='F1F5F7')
            widths[j-1]=max(widths[j-1],min(65,len(str(value or ''))+2))
        if i>1 and name=='Codebook':ws.row_dimensions[i].height=44
    ws.row_dimensions[1].height=30
    ws.freeze_panes='A2'
    ws.auto_filter.ref=ws.dimensions
    for j,w in enumerate(widths,1):ws.column_dimensions[get_column_letter(j)].width=max(12,min(65,w))
    return ws

def workbook_bytes(csv_data, configs, quality_labels, phase):
    reader=csv.DictReader(io.StringIO(csv_data.lstrip('\ufeff')))
    headers=reader.fieldnames or []
    required={'respondent_id','group','completed','study_phase','config_revision','quality_flags',*DEMO_FIELDS}
    if not required.issubset(headers) or len(set(headers))!=len(headers):raise ValueError('Unexpected V1.6 CSV fields')
    rows=[{k:typed(k,r[k]) for k in headers} for r in reader]
    if any(r['study_phase']!=phase for r in rows) and phase!='all':raise ValueError('Phase mismatch in export')
    wb=Workbook();wb.remove(wb.active)
    add_table(wb,'Responses',headers,[[r[k] for k in headers] for r in rows])
    meta=['respondent_id','study_phase','config_revision','group','completed']
    add_table(wb,'Demographics',meta+DEMO_FIELDS+(['respondent_name'] if 'respondent_name' in headers else []),[[r[k] for k in meta+DEMO_FIELDS+(['respondent_name'] if 'respondent_name' in headers else [])] for r in rows])
    flag_fields=meta+['elapsed_seconds','watch_seconds','coverage','manipulation','quality_flags']
    add_table(wb,'Quality Flags',flag_fields,[[r[k] for k in flag_fields] for r in rows if r['quality_flags']])
    used={r['config_revision'] for r in rows}
    # Include every registered instrument in the codebook, including empty exports.
    code_rows=[['variable','',k,v,''] for k,v in META.items()]
    code_rows += [['quality flag','',k,v,''] for k,v in quality_labels.items()]
    for rev,cfg in sorted(configs.items()):
        included='yes' if rev in used else 'no'
        for q in cfg['questions']:
            code_rows.append(['question',rev,q['id'],q['text'],included])
        for k in ('title','introduction','ai_label','debriefing','video_sha256','video_url'):
            code_rows.append(['configuration',rev,k,cfg.get(k,''),included])
    code_rows.append(['note','','scale','Likert 1–7; raw scores. Validate scoring/reverse coding before analysis. Blank = missing or not applicable; prefer_not is valid.',''])
    code_rows.append(['note','','review','Flags are non-destructive review signals. Do not pool different revisions without a justified harmonization plan.',''])
    add_table(wb,'Codebook',['type','config_revision','field','description','in_export'],code_rows)
    def summary(label,p,rev,g,subset):
        n=sum(r['group'] in ('A','B') for r in subset);done=sum(r['completed']==1 for r in subset)
        return [label,p,rev,g,n,done,n-done,done/n if n else None,sum(bool(r['quality_flags']) and r['completed']==1 for r in subset),sum(r.get('quota_status')=='primary' for r in subset),sum(r.get('quota_status')=='additional' for r in subset),sum(not r['group'] for r in subset)]
    sums=[summary('Total',phase,'all','all',rows)]
    for p,rev in sorted({(r['study_phase'],r['config_revision']) for r in rows}):
        for g in ('A','B',None):
            sums.append(summary('By revision',p,rev,g,[r for r in rows if (r['study_phase'],r['config_revision'],r['group'])==(p,rev,g)]))
    ws=add_table(wb,'Summary',['scope','study_phase','config_revision','group','assigned','completed','incomplete','completion_rate','completed_flagged','primary_completed','additional_completed','consented_unassigned'],sums)
    for c in ws['H'][1:]:c.number_format='0.0%'
    # Put the full response sheet first and leave all source rows untouched.
    out=io.BytesIO();wb.save(out);return out.getvalue()
