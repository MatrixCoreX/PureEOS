from pathlib import Path
import sys,json,subprocess,os,datetime
R=Path('/opt/pureeos-storage-recovery-20261127-r1');A=Path('/opt/pureeos-testnet-cpu-stability-20261119-r1');sys.path.insert(0,str(A))
out={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
for name in ['MIGRATION_LATEST.json','COLD_MIGRATION_FAILURE.json','COLD_MIGRATION_RESULT.json','PEAK_INDEX_RECONCILED.json','PEAK_OPTIMIZATION_RESULT.json','RESTORE25_LATEST.json','RESTORE25_FAILURE.json','RESTORE25_RESULT.json','RESTORE25_LAUNCHED.json','AUDIT25_LATEST.json','RECEIPT_AUDIT_RESULT.json','FINAL_AUDIT_RESULT.json','FINAL_AUDIT_FAILURE.json','STORAGE_FINAL_AUDIT_RESULT.json','HISTORY_REFRESH_BEFORE.json','HISTORY_REFRESH_RESULT.json','HISTORY_REFRESH_TIMER_RESULT.json','HISTORY_REFRESH_LATEST.json']:
 p=R/name
 if p.exists():out[name]=json.loads(p.read_text())
out['units']={u:subprocess.run(['systemctl','show',u,'-p','MainPID,ActiveState,SubState,Result'],capture_output=True,text=True,timeout=10).stdout for u in ['pureeos-cold-migration-r2-20261127.service','pureeos-restore25-20261127.service','pureeos-restore25-r2-20261127.service','pureeos-restore25-r3-20261127.service','pureeos-peak-optimize-20261127.service','pureeos-peak-optimize-r2-20261127.service','pureeos-peak-optimize-r3-20261127.service','pureeos-audit25-20261127.service','pureeos-history-refresh-qualify-20261127.service','pureeos-auto-replacement-20261119.timer']}
out['CPU_pressure']=Path('/proc/pressure/cpu').read_text();out['root_available']=os.statvfs('/').f_bavail*os.statvfs('/').f_frsize
out['jobs']=[]
for p in sorted((A/'jobs').glob('*/STATE.json')):
 j=json.loads(p.read_text());out['jobs'].append({k:j[k]for k in ['id','replaces','name','stage','created_utc','reserved_units','create_receipt','fund_receipt','register_receipt']if k in j})
from replacement_chain import ChainAdapter
with ChainAdapter(A)as adapter:out['context'],out['retired_pending']=adapter.context()
out['peak_optimize_r2_journal']=subprocess.run(['journalctl','-u','pureeos-peak-optimize-r2-20261127.service','pureeos-peak-optimize-r3-20261127.service','pureeos-audit25-20261127.service','pureeos-history-refresh-qualify-20261127.service','-n','14','--no-pager','-o','cat'],capture_output=True,text=True,timeout=10).stdout
out['history_refresh_journal']=subprocess.run(['journalctl','-u','pureeos-history-refresh-qualify-20261127.service','-n','15','--no-pager','-o','cat'],capture_output=True,text=True,timeout=10).stdout
print(json.dumps(out))
