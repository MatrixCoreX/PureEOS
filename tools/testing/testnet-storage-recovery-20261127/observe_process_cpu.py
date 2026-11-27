from pathlib import Path
import os,json,time,sys
sys.path.insert(0,'/opt/pureeos-testnet-stall-recovery-20261116-r1');import stability_guard as g
names={g.state(v['unit'])['MainPID']:n for n,v in g.load('GUARD_NODE_MAP.json').items()}
def snap():
 out={}
 for p in Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:
   s=(p/'stat').read_text().rsplit(')',1)[1].split();out[p.name]=(int(s[11])+int(s[12]),int(s[19]))
  except OSError:pass
 return out
start=snap();stamp=time.monotonic();time.sleep(15);end=snap();elapsed=time.monotonic()-stamp;hz=os.sysconf('SC_CLK_TCK');out=[]
for pid,(ticks,birth)in end.items():
 if pid not in start or start[pid][1]!=birth:continue
 cpu=(ticks-start[pid][0])/hz/elapsed*100
 if cpu<.3:continue
 p=Path('/proc')/pid
 try:
  args=[v.decode(errors='replace')for v in(p/'cmdline').read_bytes().split(b'\0')if v]
  out.append({'PID':int(pid),'role':names.get(pid),'CPU_percent_one_core':round(cpu,2),'comm':(p/'comm').read_text().strip(),'script_paths':[a for a in args if a.startswith('/opt/')and a.endswith(('.py','.js'))],'cgroup':(p/'cgroup').read_text().strip()})
 except OSError:pass
print(json.dumps({'elapsed_seconds':elapsed,'CPU_pressure':Path('/proc/pressure/cpu').read_text(),'processes':sorted(out,key=lambda x:-x['CPU_percent_one_core'])}))
