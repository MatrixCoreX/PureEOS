from pathlib import Path
import json,time,os,datetime
R=Path('/opt/pureeos-storage-recovery-20261127-r1');A=Path('/opt/pureeos-testnet-cpu-stability-20261119-r1');last=None
for _ in range(160):
 o={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'root_free_GiB':round(os.statvfs('/').f_bavail*os.statvfs('/').f_frsize/1024**3,3)}
 for name in ['MIGRATION_LATEST.json','RESTORE25_LATEST.json','AUDIT25_LATEST.json']:
  p=R/name
  if p.exists():
   x=json.loads(p.read_text());o[name]={k:x[k]for k in ['index','phase','completed','status','owner','name','stage','samples','new_producers_seen']if k in x}
 o['jobs']=[{k:x[k]for k in ['name','stage']}for p in sorted((A/'jobs').glob('*/STATE.json'))if(x:=json.loads(p.read_text()))['replaces']!='sydneyunswcs']
 for name in ['COLD_MIGRATION_FAILURE.json','RESTORE25_FAILURE.json','FINAL_AUDIT_FAILURE.json']:
  if(R/name).exists():o[name]=json.loads((R/name).read_text())
 o['final_PASS']=(R/'FINAL_AUDIT_RESULT.json').exists()
 print(json.dumps(o),flush=True)
 if o['final_PASS']or any('FAILURE' in k for k in o):break
 time.sleep(15)
