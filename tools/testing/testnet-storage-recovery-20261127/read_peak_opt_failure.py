from pathlib import Path
import subprocess,json
R=Path('/opt/pureeos-storage-recovery-20261127-r1');o={'journal':subprocess.run(['journalctl','-u','pureeos-peak-optimize-20261127.service','-n','30','-o','cat','--no-pager'],capture_output=True,text=True,timeout=15).stdout}
for n in ['PEAK_OPTIMIZATION_STARTED.json','PEAK_OPTIMIZATION_RESULT.json','PEAK_INDEX_RECONCILED.json']:
 if(R/n).exists():o[n]=json.loads((R/n).read_text())
print(json.dumps(o))
