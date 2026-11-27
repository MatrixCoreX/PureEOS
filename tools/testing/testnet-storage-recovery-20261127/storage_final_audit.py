"""Read-only binding checks plus flush of the new cold-data filesystem."""
from pathlib import Path
import datetime,json,os,subprocess,time
R=Path('/opt/pureeos-storage-recovery-20261127-r1');M=Path('/srv/pureeos-testnet-storage');UUID='70ea6543-39d3-4a8e-a453-5cb8a0f39bae'
while not(R/'COLD_MIGRATION_RESULT.json').exists():
 assert not(R/'COLD_MIGRATION_FAILURE.json').exists();time.sleep(10)
x=json.loads((R/'COLD_MIGRATION_RESULT.json').read_text());assert x['status']=='PASS_COLD_DATA_MIGRATED_ORIGINAL_PATHS_PRESERVED'and len(x['completed'])==24
p=subprocess.run(['sync','-f',str(M)],capture_output=True,text=True,timeout=180);assert p.returncode==0
fstab=Path('/etc/fstab').read_text().splitlines();volumes=[l for l in fstab if l.startswith('UUID='+UUID+' ')];assert len(volumes)==1
proof=[]
for entry in x['completed']:
 source=Path(entry['source']);dest=Path(entry['destination']);assert os.path.ismount(source)and source.stat().st_dev==M.stat().st_dev
 assert source.stat().st_ino==dest.stat().st_ino
 assert fstab.count(entry['fstab_entry'])==1
 mounted=json.loads(subprocess.run(['findmnt','-J','-o','UUID,TARGET',str(source)],capture_output=True,text=True,check=True).stdout)['filesystems'][0];assert mounted['uuid']==UUID
 proof.append({'source':str(source),'destination':str(dest),'same_mounted_inode':True,'boot_binding_once':True,'content_proof':entry['copied_proof']})
G=Path('/opt/pureeos-testnet-stall-recovery-20261116-r1')
latest={n:json.loads((G/n).read_text())for n in ['LOG_CLEANUP_LATEST.json','GUARD_LATEST.json']if(G/n).exists()}
o={'status':'PASS_24_COLD_BINDINGS_DURABLE_AND_BOOT_PERSISTENT','utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'UUID':UUID,'proofs':proof,'root_available':os.statvfs('/').f_bavail*os.statvfs('/').f_frsize,'volume_available':os.statvfs(M).f_bavail*os.statvfs(M).f_frsize,'new_volume_syncfs_complete':True,'existing_automation_latest':latest,'journal_usage':subprocess.run(['journalctl','--disk-usage'],capture_output=True,text=True,timeout=10).stdout}
(R/'STORAGE_FINAL_AUDIT_RESULT.json').write_text(json.dumps(o,indent=2)+'\n');print(json.dumps({'status':o['status'],'root_available':o['root_available'],'volume_available':o['volume_available']}),flush=True)
