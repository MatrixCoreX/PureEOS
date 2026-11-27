"""Qualify the user's25-member rotation pool, with exact production/standby coverage."""
from pathlib import Path
import json,os,sys,time,subprocess
R=Path('/opt/pureeos-storage-recovery-20261127-r1');A=Path('/opt/pureeos-testnet-cpu-stability-20261119-r1');sys.path.insert(0,str(A))
from replacement_chain import ChainAdapter,guard
from replacement_store import save,load
assert not(R/'DEMO_FINAL_AUDIT_RESULT.json').exists()
restored=load(R/'RESTORE25_RESULT.json');receipt_audit=load(R/'RECEIPT_AUDIT_RESULT.json');assert receipt_audit['status']=='PASS_12_ONCE_BROADCAST_CANONICAL_TRANSACTIONS'
new={j['name']for j in restored['replacements']};proofs=load(R/'ADDITIONAL_PRODUCTION_PROOFS.json')['proofs'];assert len(proofs)>=2
with ChainAdapter(A)as a:a.trust_checks(retire=False)
for name,p in proofs.items():
 for port in [8888,8890]:
  info=guard.rpc('get_info',port=port);b=guard.rpc('get_block',{'block_num_or_id':p['block_num']},port=port);assert info['last_irreversible_block_num']>=p['block_num']and b['id']==p['block_id']and b['producer']==name
nodes=guard.load('GUARD_NODE_MAP.json');assert len(nodes)==25
node_proofs=[]
for name,node in nodes.items():
 pid=guard.state(node['unit'])['MainPID'];guard.assert_native_binding(node,pid)
 assert guard.sha(Path(node['config_dir'])/'config.ini')==node['config_sha256']
 assert Path(node['data_dir']).stat().st_dev==Path('/').stat().st_dev
 if name in new:
  info=guard.rpc('get_info',port=node['rpc_port']);assert info['chain_id']==guard.CHAIN and guard.age(info['head_block_time'])<5 and guard.age(info['last_irreversible_block_time'])<20
  node_proofs.append({'name':name,'PID':pid,'fresh_canonical_runtime':True,'config_SHA256':node['config_sha256'],'real_safety_exists':(Path(node['data_dir'])/'finalizers/safety.dat').is_file()})
samples=[];versions=set(load(R/'AUDIT25_LATEST.json')['active_schedule_versions'])
for i in range(12):
 with ChainAdapter(A)as a:c,_=a.context()
 schedule=guard.rpc('get_producer_schedule');versions.add(schedule['active']['version']);info=guard.rpc('get_info');b=guard.rpc('get_block',{'block_num_or_id':info['last_irreversible_block_num']},port=8890)
 assert c['eligible']==25 and c['policy_count']==21 and c['threshold']==15 and c['recent']>=19 and c['all_running']and c['head_age']<5 and c['LIB_age']<20
 if b['producer']in new:proofs.setdefault(b['producer'],{'block_num':b['block_num'],'block_id':b['id'],'timestamp':b['timestamp'],'producer':b['producer'],'two_source_native_canonical_irreversible':False})
 samples.append({'utc':guard.now(),**c})
 if i<11:time.sleep(5)
rows=guard.rows();assert sum(bool(r['banned'])for r in rows.values())==26
with ChainAdapter(A)as a:
 producers=a.table('producersv2');maintenance=a.table('bpmaint');assert len(producers)==52 and len([r for r in maintenance if r['state']==2])==1
active=[v['producer_name']for v in schedule['active']['producers']];assert len(active)==21
assert all(not rows[n]['banned']and rows[n]['zero_windows']==0 for n in new)
rotation=guard.rpc('get_table_rows',{'code':'eosio','scope':'eosio','table':'rotation','json':True,'limit':1})['rows'][0]
waiting={n:rows[n]for n in new-set(proofs)}
assert all(n not in active for n in waiting),'Still observe an active new node until a canonical produced block is found'
assert len(versions)>=2
unit_names=['pureeos-auto-replacement-20261119.timer','pureeos-stability-memory-20261116.timer','pureeos-stability-logs-20261116.timer','pureeos-history-refresh-20261127.timer'];timers={u:guard.state(u)for u in unit_names};assert all(x['ActiveState']=='active'for x in timers.values())
assert all(guard.run(['systemctl','is-enabled',u]).stdout.strip()=='enabled'for u in unit_names)
for name,p in proofs.items():
 blocks=[]
 for port in [8888,8890]:
  info=guard.rpc('get_info',port=port);b=guard.rpc('get_block',{'block_num_or_id':p['block_num']},port=port);assert info['last_irreversible_block_num']>=p['block_num']and b['producer']==name and b['id']==p['block_id'];blocks.append(b)
 p['two_source_native_canonical_irreversible']=True
out={'status':'PASS_25_ELIGIBLE_POOL_NATIVE21_15_REAL_ROTATION_AND_VERIFIED_STANDBYS','utc':guard.now(),'eligible_BPs':25,'registered':52,'banned':26,'maintenance':1,'active_schedule_members':21,'standby_count':4,'active_schedule_versions_observed':sorted(versions),'actual_new_production':proofs,'new_nodes_still_standby':waiting,'new_runtime_proofs':node_proofs,'fresh_health_samples':samples,'max_head_age':max(c['head_age']for c in samples),'max_LIB_age':max(c['LIB_age']for c in samples),'min_recent_strong_votes':min(c['recent']for c in samples),'timers':timers,'native_rotation_state':rotation,'root_available':os.statvfs('/').f_bavail*os.statvfs('/').f_frsize,'volume_available':os.statvfs('/srv/pureeos-testnet-storage').f_bavail*os.statvfs('/srv/pureeos-testnet-storage').f_frsize,'qualification_limit':'The initial8minute observer passed96health samples and observed3schedule versions but stopped at its self-imposed all4-new-producers assertion. Two new nodes remain normal FIFO standbys, zero absence windows; this failure is preserved. User scope is25eligibleBPs demonstrating rotation, not simultaneous production byall25 or forced advance of the native FIFO.','no_native_rules_or_bans_or_treasury_or_supply_or_phone_changes':True,'CPU_still_busy':True}
assert out['root_available']>=25*1024**3
save(R/'DEMO_FINAL_AUDIT_RESULT.json',out);print(json.dumps({'status':out['status'],'actual_new_production':list(proofs),'new_standby':list(waiting),'max_head_age':out['max_head_age'],'max_LIB_age':out['max_LIB_age'],'root_free_GiB':out['root_available']/1024**3}),flush=True)
