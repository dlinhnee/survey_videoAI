"""V1.7 installer. Stop the server and run from ai_survey_mysql."""
from pathlib import Path
import os
import sys
import tempfile

RUNTIME = '"""V1.7: read-only Excel export using the existing version-aware CSV source."""\nimport csv\nimport io\nimport re\nfrom collections import Counter\nfrom datetime import datetime\nfrom openpyxl import Workbook\nfrom openpyxl.styles import Font, PatternFill, Alignment\nfrom openpyxl.utils import get_column_letter\n\nDEMO_FIELDS = [\'age_group\',\'gender\',\'education\',\'occupation\',\'ad_frequency\',\'ai_familiarity\']\nMETA = {\n    \'respondent_id\':\'Anonymous session identifier (text)\', \'group\':\'A = AI disclosure; B = no disclosure\',\n    \'ai_disclosure\':\'1 = A; 0 = B\', \'completed\':\'1 = submitted; 0 = not submitted\',\n    \'consent_at\':\'Consent timestamp (UTC)\', \'video_at\':\'Video completion timestamp (UTC)\',\n    \'submitted_at\':\'Submission timestamp (UTC)\', \'watch_seconds\':\'Browser-reported playback seconds\',\n    \'coverage\':\'Browser-reported coverage, fraction 0–1\', \'manipulation\':\'yes / no / unsure\',\n    \'study_phase\':\'demo / pilot / official\', \'elapsed_seconds\':\'Seconds from consent to submission, including breaks\',\n    \'quality_flags\':\'Semicolon-separated review flags; not exclusion decisions\',\n    \'config_revision\':\'Instrument revision; legacy-v15 is not verified historical stimulus\',\n    \'age_group\':\'Age category code\', \'gender\':\'Gender category code\', \'education\':\'Education category code\',\n    \'occupation\':\'Occupation category code\', \'ad_frequency\':\'Online ad viewing frequency code\',\n    \'ai_familiarity\':\'Self-reported AI familiarity, 1–7 or prefer_not\',\n}\n\ndef typed(k,v):\n    if v is None or v==\'\': return None\n    if k in (\'ai_disclosure\',\'completed\',\'ai_familiarity\') or re.fullmatch(r\'(AS|BA)[1-9][0-9]?\',k):\n        try: return int(v)\n        except ValueError: return v\n    if k in (\'watch_seconds\',\'coverage\',\'elapsed_seconds\'):\n        try: return float(v)\n        except ValueError: return v\n    if k in (\'consent_at\',\'video_at\',\'submitted_at\'):\n        try:\n            d=datetime.fromisoformat(v)\n            if d.tzinfo is None: return d\n        except ValueError: pass\n    return v\n\ndef add_table(wb,name,headers,rows):\n    ws=wb.create_sheet(name)\n    widths=[len(h)+2 for h in headers]\n    for i,row in enumerate([headers,*rows],1):\n        for j,value in enumerate(row,1):\n            cell=ws.cell(i,j,value)\n            if isinstance(value,str):\n                # Force literal text even for configurable labels starting with \'=\'.\n                cell.data_type=\'s\'\n            if isinstance(value,datetime):cell.number_format=\'yyyy-mm-dd hh:mm:ss\'\n            if i==1:\n                cell.font=Font(name=\'Calibri\',bold=True,color=\'FFFFFF\')\n                cell.fill=PatternFill(\'solid\',fgColor=\'244B60\')\n                cell.alignment=Alignment(vertical=\'center\',wrap_text=True)\n            else:\n                cell.alignment=Alignment(vertical=\'top\',wrap_text=True)\n                if i%2==0:cell.fill=PatternFill(\'solid\',fgColor=\'F1F5F7\')\n            widths[j-1]=max(widths[j-1],min(65,len(str(value or \'\'))+2))\n        if i>1 and name==\'Codebook\':ws.row_dimensions[i].height=44\n    ws.row_dimensions[1].height=30\n    ws.freeze_panes=\'A2\'\n    ws.auto_filter.ref=ws.dimensions\n    for j,w in enumerate(widths,1):ws.column_dimensions[get_column_letter(j)].width=max(12,min(65,w))\n    return ws\n\ndef workbook_bytes(csv_data, configs, quality_labels, phase):\n    reader=csv.DictReader(io.StringIO(csv_data.lstrip(\'\\ufeff\')))\n    headers=reader.fieldnames or []\n    required={\'respondent_id\',\'group\',\'completed\',\'study_phase\',\'config_revision\',\'quality_flags\',*DEMO_FIELDS}\n    if not required.issubset(headers) or len(set(headers))!=len(headers):raise ValueError(\'Unexpected V1.6 CSV fields\')\n    rows=[{k:typed(k,r[k]) for k in headers} for r in reader]\n    if any(r[\'study_phase\']!=phase for r in rows) and phase!=\'all\':raise ValueError(\'Phase mismatch in export\')\n    wb=Workbook();wb.remove(wb.active)\n    add_table(wb,\'Responses\',headers,[[r[k] for k in headers] for r in rows])\n    meta=[\'respondent_id\',\'study_phase\',\'config_revision\',\'group\',\'completed\']\n    add_table(wb,\'Demographics\',meta+DEMO_FIELDS,[[r[k] for k in meta+DEMO_FIELDS] for r in rows])\n    flag_fields=meta+[\'elapsed_seconds\',\'watch_seconds\',\'coverage\',\'manipulation\',\'quality_flags\']\n    add_table(wb,\'Quality Flags\',flag_fields,[[r[k] for k in flag_fields] for r in rows if r[\'quality_flags\']])\n    used={r[\'config_revision\'] for r in rows}\n    # Include every registered instrument in the codebook, including empty exports.\n    code_rows=[[\'variable\',\'\',k,v,\'\'] for k,v in META.items()]\n    code_rows += [[\'quality flag\',\'\',k,v,\'\'] for k,v in quality_labels.items()]\n    for rev,cfg in sorted(configs.items()):\n        included=\'yes\' if rev in used else \'no\'\n        for q in cfg[\'questions\']:\n            code_rows.append([\'question\',rev,q[\'id\'],q[\'text\'],included])\n        for k in (\'title\',\'introduction\',\'ai_label\',\'debriefing\',\'video_sha256\',\'video_url\'):\n            code_rows.append([\'configuration\',rev,k,cfg.get(k,\'\'),included])\n    code_rows.append([\'note\',\'\',\'scale\',\'Likert 1–7; raw scores. Validate scoring/reverse coding before analysis. Blank = missing or not applicable; prefer_not is valid.\',\'\'])\n    code_rows.append([\'note\',\'\',\'review\',\'Flags are non-destructive review signals. Do not pool different revisions without a justified harmonization plan.\',\'\'])\n    add_table(wb,\'Codebook\',[\'type\',\'config_revision\',\'field\',\'description\',\'in_export\'],code_rows)\n    def summary(label,p,rev,g,subset):\n        n=len(subset);done=sum(r[\'completed\']==1 for r in subset)\n        return [label,p,rev,g,n,done,n-done,done/n if n else None,sum(bool(r[\'quality_flags\']) and r[\'completed\']==1 for r in subset)]\n    sums=[summary(\'Total\',phase,\'all\',\'all\',rows)]\n    for p,rev in sorted({(r[\'study_phase\'],r[\'config_revision\']) for r in rows}):\n        for g in (\'A\',\'B\'):\n            sums.append(summary(\'By revision\',p,rev,g,[r for r in rows if (r[\'study_phase\'],r[\'config_revision\'],r[\'group\'])==(p,rev,g)]))\n    ws=add_table(wb,\'Summary\',[\'scope\',\'study_phase\',\'config_revision\',\'group\',\'assigned\',\'completed\',\'incomplete\',\'completion_rate\',\'completed_flagged\'],sums)\n    for c in ws[\'H\'][1:]:c.number_format=\'0.0%\'\n    # Put the full response sheet first and leave all source rows untouched.\n    out=io.BytesIO();wb.save(out);return out.getvalue()\n'

MARKER = '# V1.7: Excel export'
ROUTE = '''# V1.7: Excel export
@app.get('/admin/export.xlsx', dependencies=[Depends(require_admin)])
def admin_export_excel(phase: str = 'all'):
    check_phase(phase)
    from survey_excel_runtime import workbook_bytes
    payload = workbook_bytes(csv_text(phase), CONFIGS, QUALITY_LABELS, phase)
    return Response(content=payload, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition':f'attachment; filename=survey_responses_{phase}.xlsx'})

'''

def patch(src):
    if MARKER in src: return src
    if '# V1.6: versioned survey configuration' not in src: raise ValueError('Install V1.6 first.')
    anchor = "@app.get('/admin/codebook', dependencies=[Depends(require_admin)])"
    if src.count(anchor)!=1: raise ValueError('Unexpected codebook route; no changes made.')
    src=src.replace(anchor, ROUTE+anchor,1)
    anchor='    quality_rows ='
    if src.count(anchor)!=1: raise ValueError('Unexpected Dashboard source; no changes made.')
    src=src.replace(anchor,'''    html += f'<section><h2>Xuất Excel (.xlsx)</h2><nav class="actions"><a class="btn" href="/admin/export.xlsx?phase={phase}">Tải Excel</a></nav><p class="note">Theo bộ lọc hiện tại; gồm Responses, Demographics, Quality Flags, Codebook, Summary. Không tự động loại mẫu.</p></section>'
    quality_rows =''',1)
    return src.replace('RESEARCH ADMIN · V1.6','RESEARCH ADMIN · V1.7',1)

def atomic(path,value):
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False) as f:
        f.write(value);tmp=Path(f.name)
    try:os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def main():
    root=Path.cwd()
    if not all((root/n).is_file() for n in ('app.py','survey_config.json','survey_config_runtime.py','requirements.txt','.gitignore')):
        sys.exit('Open the existing V1.6 ai_survey_mysql project first.')
    try:import openpyxl
    except ImportError:sys.exit('Install first: python -m pip install openpyxl')
    names=['app.py','requirements.txt','.gitignore','survey_excel_runtime.py']
    old={n:(root/n).read_text(encoding='utf-8') for n in names if (root/n).is_file()}
    new=old.copy()
    try:
        new['app.py']=patch(old['app.py']);compile(new['app.py'],'app.py','exec')
        new['survey_excel_runtime.py']=RUNTIME;compile(RUNTIME,'survey_excel_runtime.py','exec')
        if not any(line.strip().lower().startswith('openpyxl') for line in old['requirements.txt'].splitlines()):new['requirements.txt']=old['requirements.txt'].rstrip()+'\nopenpyxl>=3.1,<4\n'
        if '.v17-backup-*/' not in old['.gitignore'].splitlines():new['.gitignore']=old['.gitignore'].rstrip()+'\n.v17-backup-*/\n'
    except (ValueError,SyntaxError) as e:sys.exit('No source files changed: '+str(e))
    changed=[n for n in new if old.get(n)!=new[n]]
    if changed:
        backup=Path(tempfile.mkdtemp(prefix='.v17-backup-',dir=root))
        for n in changed:
            if n in old:(backup/n).write_text(old[n],encoding='utf-8')
        written=[]
        try:
            for n in changed:atomic(root/n,new[n]);written.append(n)
        except BaseException:
            for n in written:
                if n in old:atomic(root/n,old[n])
                else:(root/n).unlink(missing_ok=True)
            raise
        print('Backup:',backup.name)
    print('V1.7 installed: direct Excel export with 5 sheets.')
    print('No database, questionnaire, allocation or response data changed.')
    print('Restart: python app.py | Admin: http://localhost:8000/admin')

if __name__=='__main__':main()
