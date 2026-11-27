from pathlib import Path
import fcntl,json,os,stat,sys
sys.dont_write_bytecode=True
G=Path('/opt/pureeos-testnet-stall-recovery-20261116-r1');sys.path.insert(0,str(G));import stability_guard as g
R=Path('/opt/pureeos-storage-recovery-20261127-r1');plan=json.loads((R/'BANNED_CLEANUP_PLAN.json').read_text());assert not(R/'BANNED_CLEANUP_STARTED.json').exists()
lock=(G/'native-operation.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
rows=g.rows(port=8890);other=g.rows(port=8888);nodes=g.load('GUARD_NODE_MAP.json')
for owner,proof in plan['canonical_bans'].items():
 assert rows[owner]['banned']and other[owner]['banned']and rows[owner]['zero_windows']==other[owner]['zero_windows']==3
 assert rows[owner]['ban_final_block']==other[owner]['ban_final_block']==proof['block_num']
 for port in [8888,8890]:
  assert g.rpc('get_info',port=port)['last_irreversible_block_num']>=proof['block_num']
  assert g.rpc('get_block',{'block_num_or_id':proof['block_num']},port=port)['id']==proof['block_id']
 if owner in nodes:assert g.state(nodes[owner]['unit'])['MainPID']=='0'
for value,record in plan['files'].items():
 p=Path(value);base=Path(record['base']);assert p.resolve()==p and base in p.parents and not p.is_symlink()
 assert not any(v in ['finalizers','private','wallet','keys']for v in p.relative_to(base).parts)
 s=p.stat();assert stat.S_ISREG(s.st_mode)
 assert(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)==(record['dev'],record['ino'],record['bytes'],record['mtime_ns'])
paths=set(plan['files'])
for proc in Path('/proc').iterdir():
 if not proc.name.isdigit():continue
 refs=[]
 try:
  for fd in(proc/'fd').iterdir():
   try:refs.append(os.readlink(fd).removesuffix(' (deleted)'))
   except OSError:pass
  for line in(proc/'maps').read_text().splitlines():
   part=line.split(None,5)
   if len(part)==6:refs.append(part[5].removesuffix(' (deleted)'))
 except OSError:pass
 assert not(paths & set(refs)),'Live reference appeared; no deletion started'
active={n:v for n,v in nodes.items()if not rows[n]['banned']};before_pids={n:g.state(v['unit'])['MainPID']for n,v in active.items()};before_pids['history']=g.state('pureeos-devnet-history-20261105.service')['MainPID']
before=os.statvfs('/').f_bavail*os.statvfs('/').f_frsize
with(R/'BANNED_CLEANUP_STARTED.json').open('x')as f:json.dump({'utc':g.now(),'file_count':len(paths),'before_free':before,'before_pids':before_pids},f);f.flush();os.fsync(f.fileno())
parents=set()
for value,record in plan['files'].items():
 p=Path(value);s=p.stat();assert(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)==(record['dev'],record['ino'],record['bytes'],record['mtime_ns'])
 p.unlink()
 parent=p.parent;base=Path(record['base'])
 while parent!=base and base in parent.parents:
  if parent.name in ['finalizers','private','keys','wallet']or parent.name.startswith('data'):break
  parents.add(parent);parent=parent.parent
for p in sorted(parents,key=lambda x:len(x.parts),reverse=True):
 try:p.rmdir()
 except OSError:pass
after_pids={n:g.state(v['unit'])['MainPID']for n,v in active.items()};after_pids['history']=g.state('pureeos-devnet-history-20261105.service')['MainPID'];assert before_pids==after_pids
after=os.statvfs('/').f_bavail*os.statvfs('/').f_frsize
result={'status':'PASS_FRESH_BANNED_ONLY_CLEANUP','utc':g.now(),'deleted_files':len(paths),'owners':sorted(plan['canonical_bans']),'deleted_unique_allocated_bytes':plan['unique_allocated_bytes'],'root_available_before':before,'root_available_after':after,'net_root_free_gain':after-before,'active_BP_and_history_PIDs_unchanged':True,'keys_safety_and_evidence_retained':True,'root_still_below_replacement_25GiB':after<25*1024**3}
(R/'BANNED_CLEANUP_RESULT.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
