
from pathlib import Path
import json,os,subprocess
R=Path('/opt/pureeos-storage-recovery-20261127-r1');out={}
for name in ['COLD_MIGRATION_LAUNCHED.json','MIGRATION_LATEST.json','COLD_MIGRATION_FAILURE.json','COLD_MIGRATION_RESULT.json','PEAK_INDEX_STARTED.json','PEAK_INDEX_RESULT.json','RESTORE25_LATEST.json','RESTORE25_FAILURE.json','RESTORE25_RESULT.json']:
 p=R/name
 if p.exists():
  x=json.loads(p.read_text());out[name]=x if name!='COLD_MIGRATION_RESULT.json'else {'status':x['status'],'completed':len(x['completed']),'root_available':x['root_available']}
p=Path('/proc/411462')
if p.exists():
 args=[x.decode(errors='replace')for x in(p/'cmdline').read_bytes().split(b'\0')if x];out['Python411462']={'executable':args[0]if args else None,'script_paths':[a for a in args if a.startswith('/opt/') and a.endswith('.py')],'argument_count':len(args),'cgroup':(p/'cgroup').read_text(),'cwd':os.readlink(p/'cwd')}
out['worker_unit']=subprocess.run(['systemctl','show','pureeos-cold-migration-20261127.service','-p','ActiveState,SubState,Result,MainPID'],capture_output=True,text=True,timeout=10).stdout
out['observed_peak_unit']=subprocess.run(['systemctl','show','pureeos-devnet-companion-observed-peak-20261105.service','-p','CPUQuotaPerSecUSec,CPUWeight,Nice,MemoryCurrent,ActiveState,SubState'],capture_output=True,text=True,timeout=10).stdout
out['CPU_pressure']=Path('/proc/pressure/cpu').read_text()
out['root_available']=os.statvfs('/').f_bavail*os.statvfs('/').f_frsize


out["peak_index_unit"]=subprocess.run(["systemctl","show","pureeos-peak-index-20261127.service","-p","ActiveState,SubState,Result,MainPID"],capture_output=True,text=True,timeout=10).stdout

print(json.dumps(out))
