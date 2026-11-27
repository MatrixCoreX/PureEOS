from pathlib import Path
import json,os,socket,stat,subprocess,sys
sys.dont_write_bytecode=True
R=Path('/opt/pureeos-storage-recovery-20261127-r1');M=Path('/srv/pureeos-testnet-storage')
identifier='a6771134-c672-4cdd-8442-cef2f2da22ee';serial='man-a6771134c6724c';link=Path('/dev/disk/by-id/virtio-'+serial)
assert socket.gethostname()=='pureeos-test45-20261102-ac0414'
assert not(R/'MOUNT_STARTED.json').exists()and not(R/'MOUNT_RESULT.json').exists()
def run(args):
 p=subprocess.run(args,capture_output=True,text=True,timeout=60)
 assert p.returncode==0,'Owned volume setup command refused: '+args[0]+' '+p.stderr[:200]
 return p.stdout
run(['udevadm','settle','--timeout=15'])
assert link.is_symlink(),'Exact new Vultr mount-id device link absent'
device=link.resolve();assert str(device)=='/dev/vdb'and stat.S_ISBLK(device.stat().st_mode)
disks=json.loads(run(['lsblk','-J','-b','-o','NAME,PATH,SIZE,TYPE,FSTYPE,MOUNTPOINTS,SERIAL']))['blockdevices']
found=next(x for x in disks if x['path']==str(device))
assert found['serial']==serial and int(found['size'])==80*1024**3 and found['type']=='disk'
assert not found.get('children')and not found['fstype']and all(x is None for x in found['mountpoints'])
assert next(x for x in disks if x['name']=='vda')['children'][1]['mountpoints']==['/']
signatures=json.loads(run(['wipefs','--json','--no-act',str(device)]));assert not signatures.get('signatures')
if M.exists():assert not M.is_symlink()and not os.path.ismount(M)and not list(M.iterdir())
else:M.mkdir(parents=True,mode=0o755)
with(R/'MOUNT_STARTED.json').open('x')as f:json.dump({'volume_id':identifier,'serial':serial,'device':str(device),'preexisting_devices':disks,'blank_signature_check':True},f);f.flush();os.fsync(f.fileno())
run(['mkfs.ext4','-m','0','-L','AIC_TEST_COLD27',str(device)])
uuid=run(['blkid','-s','UUID','-o','value',str(device)]).strip();assert uuid
fstab=Path('/etc/fstab');old=fstab.read_bytes();(R/'fstab.before').write_bytes(old)
assert str(M)not in old.decode()and uuid not in old.decode()
line='UUID='+uuid+' '+str(M)+' ext4 defaults,noatime,nofail,x-systemd.device-timeout=30s 0 2\n'
with fstab.open('ab')as f:
 if old and not old.endswith(b'\n'):f.write(b'\n')
 f.write(line.encode());f.flush();os.fsync(f.fileno())
run(['systemctl','daemon-reload']);run(['mount',str(M)])
assert os.path.ismount(M)and M.stat().st_dev!=Path('/').stat().st_dev
mounted=json.loads(run(['findmnt','-J','-o','TARGET,SOURCE,FSTYPE,UUID',str(M)]))['filesystems'][0]
assert mounted['uuid']==uuid and mounted['fstype']=='ext4'and mounted['source']==str(device)
(M/'cold').mkdir(mode=0o755)
result={'status':'PASS_NEW_OWNED_80GB_HDD_FORMATTED_MOUNTED','volume_id':identifier,'mount_id':serial,'device':str(device),'UUID':uuid,'mountpoint':str(M),'fstab_entry':line.strip(),'root_volume_untouched':True,'live_no_reboot':True,'available_bytes':os.statvfs(M).f_bavail*os.statvfs(M).f_frsize}
(R/'MOUNT_RESULT.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
