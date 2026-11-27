from pathlib import Path
import datetime,fcntl,json,os,re,stat,sys
sys.dont_write_bytecode=True
G=Path('/opt/pureeos-testnet-stall-recovery-20261116-r1');sys.path.insert(0,str(G));import stability_guard as g
R=Path('/opt/pureeos-storage-recovery-20261127-r1')
assert not R.exists();R.mkdir(mode=0o700)
rows=g.rows(port=8890);other=g.rows(port=8888)
banned={n for n,x in rows.items()if x['banned']};assert banned=={n for n,x in other.items()if x['banned']}
nodes=g.load('GUARD_NODE_MAP.json')
for n in banned & set(nodes):assert g.state(nodes[n]['unit'])['MainPID']=='0','Banned native process must be reconciled first'
prefixes=[Path('/opt')/name/sub for name,sub in [
('pureeos-devnet-20261105-r1','bps'),('pureeos-bp-demo-six-20261105-r1','nodes'),
('pureeos-bp-add-two-stop-two-20261106-r1','nodes'),('pureeos-testnet-resilience-20261110-r1','nodes'),
('pureeos-testnet-new-ban-20261111-r1','nodes'),('pureeos-testnet-stall-recovery-20261116-r1','nodes'),
('pureeos-testnet-cpu-stability-20261119-r1','nodes')]]
archives=[Path('/opt/pureeos-testnet-resilience-20261110-r1/log-archives'),Path('/opt/pureeos-testnet-new-ban-20261111-r1/log-archives')]
files={};checked_roots=[];skips=[]
def add(path,owner,kind,base):
 assert path.resolve()==path and not path.is_symlink()and base in path.parents
 assert not any(p in ['finalizers','private','wallet','keys']for p in path.relative_to(base).parts)
 st=path.stat();assert stat.S_ISREG(st.st_mode)and st.st_dev==R.stat().st_dev
 files[str(path)]={'owner':owner,'kind':kind,'base':str(base),'dev':st.st_dev,'ino':st.st_ino,'bytes':st.st_size,'allocated_bytes':st.st_blocks*512,'mtime_ns':st.st_mtime_ns,'links':st.st_nlink}
for prefix in prefixes:
 for owner in sorted(banned):
  root=prefix/owner
  if not root.exists():continue
  assert not root.is_symlink()and root.resolve()==root
  checked_roots.append(str(root))
  for item in root.iterdir():
   if item.is_symlink():skips.append({'path':str(item),'reason':'symlink retained'});continue
   if item.is_file()and re.search(r'\.log(?:\.|$)',item.name):add(item,owner,'retired_runtime_log',root)
   elif item.is_dir()and item.name.startswith('data'):
    for child in item.iterdir():
     if child.name in ['blocks','state','state-history','logs']and child.is_dir():
      assert not child.is_symlink()
      for p in child.rglob('*'):
       assert not p.is_symlink()
       if p.is_file():add(p,owner,'retired_'+child.name,root)
   elif item.is_dir()and item.name in ['logs','log']:
    for p in item.rglob('*'):
     assert not p.is_symlink()
     if p.is_file()and re.search(r'\.log(?:\.|$)',p.name):add(p,owner,'retired_runtime_log',root)
for root in archives:
 if not root.exists():continue
 for p in root.iterdir():
  if not p.is_file()or p.is_symlink()or p.suffix not in ['.gz','.zst','.partial']:continue
  owners=[n for n in banned if re.search(r'(^|[-_.])'+re.escape(n)+r'([-_.]|$)',p.name)]
  if len(owners)==1:add(p,owners[0],'retired_log_archive',root)
paths={Path(p)for p in files}
references=[]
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
 for p in refs:
  if p.startswith('/')and Path(p)in paths:references.append({'PID':proc.name,'path':p})
assert not references,'A live reference prevents deletion'
canonical={}
for owner in {x['owner']for x in files.values()}:
 row=rows[owner];assert row['zero_windows']==3
 number=row['ban_final_block'];a=g.rpc('get_block',{'block_num_or_id':number},port=8888);b=g.rpc('get_block',{'block_num_or_id':number},port=8890)
 assert a['id']==b['id']
 assert min(g.rpc('get_info',port=p)['last_irreversible_block_num']for p in [8888,8890])>=number
 canonical[owner]={'block_num':number,'block_id':a['id']}
unique={}
for value in files.values():unique.setdefault((value['dev'],value['ino']),value['allocated_bytes'])
plan={'status':'PREPARED_BANNED_EXCLUSIVE_RUNTIME_AND_LOGS','utc':g.now(),'files':files,'canonical_bans':canonical,'checked_roots':checked_roots,'skips':skips,'banned_count':len(banned),'file_count':len(files),'unique_allocated_bytes':sum(unique.values()),'root_available_before':os.statvfs('/').f_bavail*os.statvfs('/').f_frsize,'retained':'Independent keys, finalizer safety, private/signed packets, shared chain source, existing active nodes and case evidence'}
(R/'BANNED_CLEANUP_PLAN.json').write_text(json.dumps(plan,indent=2)+'\n')
print(json.dumps(plan))
