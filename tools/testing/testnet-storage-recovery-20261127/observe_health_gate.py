from pathlib import Path
import sys,json,time
A=Path('/opt/pureeos-testnet-cpu-stability-20261119-r1');sys.path.insert(0,str(A))
from replacement_chain import ChainAdapter,guard
samples=[]
for _ in range(7):
 with ChainAdapter(A)as a:c,_=a.context()
 tests={'native21_15':c['policy_count']==21 and c['threshold']==15,'recent19':c['recent']>=19,'head2s':c['head_age']<2,'LIB5s':c['LIB_age']<5,'all_running':c['all_running'],'CPU_PSI90':c['cpu_pressure60']<=90,'RAM1GiB':c['RAM']>=1024**3,'swap8GiB':c['swap_free']>=8*1024**3,'disk25GiB':c['disk']>=25*1024**3,'bank14501AIC':c['bank_units']>=145010000}
 samples.append({'utc':guard.now(),'context':c,'failed_gate_names':[k for k,v in tests.items()if not v]})
 if len(samples)<7:time.sleep(5)
print(json.dumps({'status':'READONLY_CONCURRENT_REAL_HEALTH_GATE_OBSERVATION','samples':samples}))
