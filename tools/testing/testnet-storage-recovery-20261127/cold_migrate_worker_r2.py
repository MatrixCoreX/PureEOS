"""Verified cold-data relocation; original absolute paths remain bind mounts."""
from pathlib import Path
import datetime,errno,hashlib,json,os,shutil,stat,subprocess,sys

R=Path('/opt/pureeos-storage-recovery-20261127-r1')
M=Path('/srv/pureeos-testnet-storage')
UUID='70ea6543-39d3-4a8e-a453-5cb8a0f39bae'

def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,mode=0o700,exist_ok=True);temporary=path.with_name(path.name+'.tmp')
    with temporary.open('w')as f:json.dump(value,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
    temporary.replace(path)
def run(args,timeout=60):
    p=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
    if p.returncode:
        save(R/'MIGRATION_COMMAND_FAILURE.json',{'command':args[:3],'exit':p.returncode,'stderr':p.stderr[:2000]})
        raise RuntimeError('Cold migration command refused: '+args[0])
    return p.stdout
def check_volume():
    assert os.path.ismount(M)
    data=json.loads(run(['findmnt','-J','-o','UUID,SOURCE',str(M)]))['filesystems'][0]
    assert data['uuid']==UUID and data['source']=='/dev/vdb'
    assert M.stat().st_dev!=Path('/').stat().st_dev
def active_references(root):
    count=0
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():continue
        targets=[]
        for key in ['cwd','exe']:
            try:targets.append(os.readlink(proc/key))
            except OSError:pass
        try:
            for fd in(proc/'fd').iterdir():
                try:targets.append(os.readlink(fd))
                except OSError:pass
            for line in(proc/'maps').read_text().splitlines():
                q=line.split(None,5)
                if len(q)==6:targets.append(q[5])
        except OSError:pass
        count+=sum(v.startswith('/')and(Path(v.removesuffix(' (deleted)'))==root or root in Path(v.removesuffix(' (deleted)')).parents)for v in targets)
    return count

def content_digest(path):
    """Canonical content proof independent of allocated-hole layout.

    Every nonzero 1MiB logical chunk is hashed with its offset. SEEK_DATA skips
    only filesystem-guaranteed zeros; allocated zero chunks are omitted too.
    File length and chunk size bind leading/trailing holes and truncation.
    """
    chunk=1024**2;s=path.stat();indices=None
    if s.st_size>32*chunk and s.st_blocks*512<s.st_size//2:
        indices=set()
        with path.open('rb',buffering=0)as f:
            offset=0
            while offset<s.st_size:
                try:begin=os.lseek(f.fileno(),offset,os.SEEK_DATA)
                except OSError as error:
                    if error.errno==errno.ENXIO:break
                    if error.errno in [errno.EINVAL,errno.ENOTSUP]:indices=None;break
                    raise
                end=min(os.lseek(f.fileno(),begin,os.SEEK_HOLE),s.st_size)
                assert end>begin>=offset
                indices.update(range(begin//chunk,(end-1)//chunk+1));offset=end
    if indices is None:indices=range((s.st_size+chunk-1)//chunk)
    proof=hashlib.sha256(b'canonical-nonzero-chunks-v1\0'+str(s.st_size).encode()+b'\0'+str(chunk).encode()+b'\0')
    with path.open('rb')as f:
        for index in sorted(indices):
            f.seek(index*chunk);data=f.read(min(chunk,s.st_size-index*chunk))
            assert len(data)==min(chunk,s.st_size-index*chunk)
            if data.strip(b'\0'):
                proof.update(index.to_bytes(8,'big'));proof.update(hashlib.sha256(data).digest())
    return proof.hexdigest()

def digest(root,cache=None):
    cache={}if cache is None else cache;entries=[];first={};count=0;logical=0
    def visit(path,relative):
        nonlocal count,logical
        s=path.lstat();kind=stat.S_IFMT(s.st_mode)
        item=[relative,kind,stat.S_IMODE(s.st_mode),s.st_uid,s.st_gid,s.st_mtime_ns]
        attrs=[]
        for key in sorted(os.listxattr(path,follow_symlinks=False)):
            attrs.append([key,hashlib.sha256(os.getxattr(path,key,follow_symlinks=False)).hexdigest()])
        item.append(attrs)
        if stat.S_ISLNK(s.st_mode):item.append(os.readlink(path))
        elif stat.S_ISREG(s.st_mode):
            key=(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
            if key not in cache:
                cache[key]=content_digest(path)
            group=first.setdefault((s.st_dev,s.st_ino),relative)
            item.extend([s.st_size,cache[key],group]);count+=1;logical+=s.st_size
        else:assert stat.S_ISDIR(s.st_mode),'Special cold file requires review'
        entries.append(item)
        if stat.S_ISDIR(s.st_mode):
            for child in sorted(path.iterdir(),key=lambda p:p.name):visit(child,(relative+'/'if relative else'')+child.name)
    visit(root,'')
    return {'sha256':hashlib.sha256(json.dumps(entries,separators=(',',':'),ensure_ascii=False).encode()).hexdigest(),'files':count,'logical_bytes':logical},cache

def main():
    os.umask(0o077);check_volume()
    plan=json.loads((R/'COLD_MIGRATION_PLAN.json').read_text())
    assert not(R/'COLD_MIGRATION_RESULT.json').exists(),'Completed migration must not be repeated'
    assert (R/'COLD_MIGRATION_R2_RECONCILIATION.json').exists(),'Explicit stopped-worker phase reconciliation required'
    assert not(R/'COLD_MIGRATION_R2_STARTED.json').exists(),'Reconcile any interrupted R2 before resuming'
    save(R/'COLD_MIGRATION_R2_STARTED.json',{'utc':now(),'candidate_count':len(plan['candidates']),'root_available':os.statvfs('/').f_bavail*os.statvfs('/').f_frsize})
    completed=[]
    for index,entry in enumerate(plan['candidates'],1):
        check_volume();source=Path(entry['path']);target=M/'cold'/entry['destination_relative'];backup=source.with_name('.'+source.name+'.storage-original-20261127')
        event=R/'cold-events'/str(index)
        if (event/'STATE.json').exists():
            prior=json.loads((event/'STATE.json').read_text())
            if prior['phase']=='COMPLETE':
                assert os.path.ismount(source)and source.stat().st_dev==M.stat().st_dev and not backup.exists()
                assert prior['source']==str(source)and prior['destination']==str(target)
                assert json.loads(run(['findmnt','-J','-o','UUID',str(source)]))['filesystems'][0]['uuid']==UUID
                completed.append(prior);continue
            assert prior['phase']=='HASHING_SOURCE'and not target.exists()and not backup.exists(),'Only positively reconciled untouched source hash may resume'
            save(event/'R1_STOPPED_HASH_PHASE.json',prior)
        assert source.is_dir()and not source.is_symlink()and source.resolve()==source and not os.path.ismount(source)
        assert(source.stat().st_dev,source.stat().st_ino)==(entry['dev'],entry['ino'])
        assert not target.exists()and not backup.exists()
        assert active_references(source)==0,'Cold source acquired an active reference'
        event=R/'cold-events'/str(index);event.mkdir(parents=True,mode=0o700,exist_ok=True)
        state={'index':index,'source':str(source),'destination':str(target),'phase':'HASHING_SOURCE','utc':now()}
        save(event/'STATE.json',state);save(R/'MIGRATION_LATEST.json',{**state,'completed':len(completed)})
        before,cache=digest(source)
        target.mkdir(parents=True,mode=0o700)
        state.update(phase='COPYING_SPARSE_ATTRIBUTES_AND_INTERNAL_HARDLINKS',source_proof=before,utc=now());save(event/'STATE.json',state);save(R/'MIGRATION_LATEST.json',{**state,'completed':len(completed)})
        run(['cp','-a','--sparse=always',str(source)+'/.',str(target)+'/'],timeout=7200)
        state.update(phase='VERIFYING_COPY',utc=now());save(event/'STATE.json',state);save(R/'MIGRATION_LATEST.json',{**state,'completed':len(completed)})
        copied,_=digest(target);unchanged,_=digest(source,cache)
        assert copied==before==unchanged,'Full cold-tree content/metadata/hardlink digest differs'
        assert active_references(source)==0
        check_volume();assert os.statvfs(M).f_bavail*os.statvfs(M).f_frsize>8*1024**3
        state.update(phase='VERIFIED_BEFORE_BIND_CUTOVER',copied_proof=copied,utc=now());save(event/'STATE.json',state)
        source.rename(backup);source.mkdir(mode=stat.S_IMODE(entry['mode']));os.chown(source,entry['uid'],entry['gid'])
        try:
            run(['mount','--bind',str(target),str(source)])
            mounted=json.loads(run(['findmnt','-J','-o','UUID,TARGET',str(source)]))['filesystems'][0]
            assert mounted['uuid']==UUID and source.stat().st_dev==M.stat().st_dev
        except BaseException:
            if os.path.ismount(source):run(['umount',str(source)])
            source.rmdir();backup.rename(source);raise
        line=str(target)+' '+str(source)+' none bind,nofail,x-systemd.requires-mounts-for='+str(M)+' 0 0\n'
        fstab=Path('/etc/fstab');assert line not in fstab.read_text()
        with fstab.open('a')as f:f.write(line);f.flush();os.fsync(f.fileno())
        state.update(phase='BIND_MOUNTED_AND_BOOT_PERSISTENT',fstab_entry=line.strip(),utc=now());save(event/'STATE.json',state)
        # The original data is deleted only after its verified replacement is
        # mounted at the original path, with no process retaining the old tree.
        assert active_references(backup)==0 and source.stat().st_dev==M.stat().st_dev
        assert(backup.stat().st_dev,backup.stat().st_ino)==(entry['dev'],entry['ino'])
        shutil.rmtree(backup)
        state.update(phase='COMPLETE',utc=now(),original_path_is_bind_mount=True,logical_data_retained=True,root_available=os.statvfs('/').f_bavail*os.statvfs('/').f_frsize)
        save(event/'STATE.json',state);completed.append(state);save(R/'MIGRATION_LATEST.json',{**state,'completed':len(completed)})
        print(json.dumps({'completed':index,'total':len(plan['candidates']),'source':str(source),'root_free_GiB':state['root_available']/1024**3}),flush=True)
    run(['systemctl','daemon-reload'])
    result={'status':'PASS_COLD_DATA_MIGRATED_ORIGINAL_PATHS_PRESERVED','utc':now(),'completed':completed,'root_available':os.statvfs('/').f_bavail*os.statvfs('/').f_frsize,'volume_available':os.statvfs(M).f_bavail*os.statvfs(M).f_frsize,'volume_UUID':UUID,'verification':'First completed tree used full-file SHA256; remaining trees use canonical SHA256 of every nonzero logical 1MiB chunk bound to offset and length, independent of sparse allocation. Modes, owners, group, mtime, symlinks, xattrs and internal hardlink topology matched before every source copy was released.'}
    save(R/'COLD_MIGRATION_RESULT.json',result);print(json.dumps({'status':result['status'],'root_free_GiB':result['root_available']/1024**3,'volume_free_GiB':result['volume_available']/1024**3}),flush=True)

if __name__=='__main__':
    try:main()
    except BaseException as error:
        import traceback
        save(R/'COLD_MIGRATION_FAILURE.json',{'utc':now(),'type':type(error).__name__,'message':str(error),'traceback':traceback.format_exc(),'no_automatic_repetition':True})
        raise
