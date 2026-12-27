"""Replace a pair atomically in the manifest. Keep old hash-named assets for existing sessions."""
import argparse,json,shutil,tempfile,os
from pathlib import Path
from instrument import ROOT,PRODUCTS,file_hash
p=argparse.ArgumentParser();p.add_argument('product',choices=PRODUCTS);p.add_argument('--a',required=True,type=Path);p.add_argument('--b',required=True,type=Path);a=p.parse_args()
sources={'A':a.a.expanduser(),'B':a.b.expanduser()};entries={}
for g,f in sources.items():
    if not f.is_file() or f.suffix.lower()!='.mp4' or f.stat().st_size==0:raise SystemExit('Invalid MP4: '+str(f))
    entries[g]=file_hash(f)+'.mp4'
if entries['A']==entries['B']:raise SystemExit('A/B must differ.')
path=ROOT/'questionnaire.json';cfg=json.loads(path.read_text())
other={f for k,v in cfg['stimuli'].items() if k!=a.product for f in v['files'].values()}
if set(entries.values())&other:raise SystemExit('File already used by another product.')
for g,f in sources.items():
    dst=ROOT/'assets'/entries[g]
    if dst.exists() and file_hash(dst)!=dst.stem:raise SystemExit('Existing hash mismatch; stop.')
    if not dst.exists():
        tmp=dst.with_suffix('.tmp')
        shutil.copyfile(f,tmp)
        if file_hash(tmp)!=dst.stem:tmp.unlink();raise SystemExit('Copy verification failed.')
        os.replace(tmp,dst)
cfg['stimuli'][a.product]['files']=entries;cfg['official_ready']=False
temp=path.with_suffix('.tmp');temp.write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+'\n');os.replace(temp,path)
print('Updated pair for',a.product,'— old files retained. Review both 10-second MP4s, restart server; official readiness reset to false.')
