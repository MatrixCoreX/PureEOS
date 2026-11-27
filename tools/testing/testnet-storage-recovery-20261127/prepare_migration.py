from pathlib import Path
import datetime,json,os,subprocess,sys,time
os.nice(19);subprocess.run(['ionice','-c','3','-p',str(os.getpid())],capture_output=True,check=True)
R=Path('/opt/pureeos-storage-recovery-20261127-r1');assert not(R/'COLD_MIGRATION_PLAN.json').exists()
roots=['/opt/pureeos-android-wallet-20261104-r1/tools/android-sdk','/opt/pureeos-keynet-20261103-r2/bps','/opt/pureeos-keynet-20261103-r2/history/state-history','/opt/pureeos-keynet-20261103-r2/history/data','/opt/pureeos-keynet-20261103-r2/founder','/opt/pureeos-test45-20261102-r1','/opt/pureeos-test30-20261103-r1','/opt/pureeos-key-v1-20261103-r1','/opt/pureeos-key-history-20261103-r1','/opt/pureeos-system-signup-fix-20261105-r2','/opt/pureeos-system-signup-20261105-r1','/opt/pureeos-keynet-20261103-r1','/opt/pureeos-system-signup-rollout-20261105-r1','/opt/pureeos-dev-account-genesis-20261105-r1/source','/opt/pureeos-dev-account-genesis-20261105-r1/source-4','/opt/pureeos-dev-account-genesis-20261105-r1/source-5','/opt/pureeos-dev-account-genesis-20261105-r1/test-source-8','/opt/pureeos-dev-account-genesis-20261105-r1/cache','/opt/pureeos-testnet-resilience-20261110-r1/log-archives','/opt/pureeos-explorer-fee-estimate-20261103-r1','/opt/pureeos-explorer-key-rate-20261104-r3','/opt/pureeos-explorer-named-account-20261103-r1','/opt/pureeos-test30-20261103-r2','/opt/pureeos-key-atomic-ram-20261105-r1']
refs=[]
def process_sample():
 out={}
 for p in Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:
   v=(p/'stat').read_text().rpartition(')')[2].split();ticks=int(v[11])+int(v[12]);comm=(p/'comm').read_text().strip();out[p.name]=(ticks,comm)
  except (OSError,ValueError):continue
 return out
for proc in Path('/proc').iterdir():
 if not proc.name.isdigit():continue
 targets=[]
 for n in ['cwd','exe']:
  try:targets.append(os.readlink(proc/n))
  except OSError:pass
 try:
  for fd in(proc/'fd').iterdir():
   try:targets.append(os.readlink(fd))
   except OSError:pass
  for line in(proc/'maps').read_text().splitlines():
   q=line.split(None,5)
   if len(q)==6:targets.append(q[5])
 except OSError:pass
 for value in targets:
  if value.startswith('/'):refs.append((proc.name,value.removesuffix(' (deleted)')))
selected=[];skipped=[]
for value in roots:
 p=Path(value)
 if not p.exists():continue
 if p.is_symlink()or p.resolve()!=p:skipped.append({'path':value,'reason':'already redirected/symlink'});continue
 matches=[{'PID':pid,'path':v}for pid,v in refs if Path(v)==p or p in Path(v).parents]
 if matches:skipped.append({'path':value,'reason':'active process reference','count':len(matches)});continue
 q=subprocess.run(['du','-s','-x','-B1',value],capture_output=True,text=True,timeout=20);assert q.returncode==0
 size=int(q.stdout.split()[0]);s=p.stat()
 selected.append({'path':value,'allocated_bytes':size,'dev':s.st_dev,'ino':s.st_ino,'mode':s.st_mode,'uid':s.st_uid,'gid':s.st_gid,'destination_relative':str(p.relative_to('/opt'))})
start=time.monotonic();before=process_sample();time.sleep(3);after=process_sample();elapsed=time.monotonic()-start;hz=os.sysconf('SC_CLK_TCK');top=[]
for pid,(ticks,comm)in after.items():
 if pid in before:top.append({'PID':pid,'comm':comm,'CPU_percent':round(100*(ticks-before[pid][0])/hz/elapsed,2)})
plan={'status':'PREPARED_INACTIVE_DATA_MIGRATION_ONLY','utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'candidates':selected,'skipped':skipped,'total_allocated_bytes':sum(x['allocated_bytes']for x in selected),'all_candidate_active_refs_absent':True,'CPU_top':sorted(top,key=lambda x:x['CPU_percent'],reverse=True)[:30],'cpu_pressure':Path('/proc/pressure/cpu').read_text(),'data_retention':'Move byte-identical data with ownership/permissions/hardlinks/xattrs retained; atomic source-path redirection only after verification; no deletion of logical evidence or private keys; active chain directories excluded.'}
(R/'COLD_MIGRATION_PLAN.json').write_text(json.dumps(plan,indent=2)+'\n');print(json.dumps(plan))
