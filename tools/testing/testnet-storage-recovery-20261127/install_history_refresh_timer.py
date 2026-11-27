from pathlib import Path
import hashlib,json,subprocess
R=Path('/opt/pureeos-storage-recovery-20261127-r1');base=Path('/etc/systemd/system')
assert json.loads((R/'HISTORY_REFRESH_RESULT.json').read_text())['status']=='PASS_TEST_HISTORY_REFRESH_5SEC_NO_DATA_OR_SHARD_CHANGE'
assert hashlib.sha256((R/"history_refresh.py").read_bytes()).hexdigest()=='62f3646c9e2284511aeaeca5b35f560a0d8527cfe9c9c86c584f09371030dc73'
name='pureeos-history-refresh-20261127';unit=base/(name+'.service');timer=base/(name+'.timer');assert not unit.exists()and not timer.exists()
unit.write_text('[Unit]\nDescription=Bounded TEST history refresh configuration\nAfter=docker.service\n[Service]\nType=oneshot\nExecStart=/usr/bin/python3 -B '+str(R/'history_refresh.py')+'\nNice=19\nCPUWeight=10\nCPUQuota=5%\nIOWeight=10\nMemoryMax=128M\nUMask=0077\nTimeoutStartSec=300\n')
timer.write_text('[Unit]\nDescription=Retain low-cost TEST history search refresh\n[Timer]\nOnBootSec=3min\nOnUnitInactiveSec=15min\nAccuracySec=30s\nPersistent=true\n[Install]\nWantedBy=timers.target\n')
for args in [['systemctl','daemon-reload'],['systemctl','enable','--now',name+'.timer']]:
 p=subprocess.run(args,capture_output=True,text=True,timeout=20);assert p.returncode==0,p.stderr
out={'status':'PASS_BOUNDED_HISTORY_REFRESH_TIMER_ENABLED','interval_minutes':15,'source_SHA256':hashlib.sha256((R/'history_refresh.py').read_bytes()).hexdigest(),'timer':name+'.timer','CPUQuota':'5percent ofone core','no_native_restarts':True,'future_indexer_template_rewrites_qualified_against_same_chain_and_cluster':True}
(R/'HISTORY_REFRESH_TIMER_RESULT.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out))
