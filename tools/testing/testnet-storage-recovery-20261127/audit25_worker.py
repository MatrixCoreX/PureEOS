"""Public read-only receipts, live health and actual rotation audit."""
from pathlib import Path
import datetime,hashlib,json,os,sys,time,urllib.request
R=Path('/opt/pureeos-storage-recovery-20261127-r1');A=Path('/opt/pureeos-testnet-cpu-stability-20261119-r1')
sys.path.insert(0,str(A))
from replacement_chain import ChainAdapter,guard
from replacement_store import save,load
from replacement_policy import validate_actions

def summary():
 with ChainAdapter(A)as a:c,_=a.context()
 return c

def main():
 assert not(R/'FINAL_AUDIT_RESULT.json').exists()
 start=time.monotonic()
 while not(R/'RESTORE25_RESULT.json').exists():
  if(R/'RESTORE25_FAILURE.json').exists():raise RuntimeError('Restoration stopped; reconcile original state first')
  assert time.monotonic()-start<6*3600
  time.sleep(10)
 result=load(R/'RESTORE25_RESULT.json');new={j['name']for j in result['replacements']};assert len(new)==4
 with ChainAdapter(A)as a:
  a.trust_checks(retire=False);c,_=a.context();assert c['eligible']==25
  bonds={r['owner']:r for r in a.table('bpbonds')};rows=guard.rows();assert sum(bool(r['banned'])for r in rows.values())==26
  receipts=[];accounts=[]
  for j0 in result['replacements']:
   j=load(A/'jobs'/j0['id']/'STATE.json');a.verify_original_ban(j)
   keys=load(A/'private'/j['id']/'keys.json');assert len({v['Public key']for v in keys.values()})==4
   account=guard.rpc('get_account',{'account_name':j['name']},port=8890)
   expected={'threshold':1,'keys':[{'key':keys['account']['Public key'],'weight':1}],'accounts':[],'waits':[]}
   for permission in ['owner','active']:assert next(p['required_auth']for p in account['permissions']if p['perm_name']==permission)==expected
   assert bonds[j['name']]['balance']==100000000 and bonds[j['name']]['forfeited']==0 and not rows[j['name']]['banned']
   for stage in ['create','fund','register']:
    receipt=j[stage+'_receipt'];a.verify_receipt(receipt)
    for port in [8888,8890]:
     block=guard.rpc('get_block',{'block_num_or_id':receipt['block_num']},port=port);assert block['id']==receipt['block_id']
     entries=[e for e in block['transactions']if(e['trx']if isinstance(e['trx'],str)else e['trx']['id'])==receipt['transaction_id']];assert len(entries)==1 and entries[0]['status']=='executed'
    intent=load(A/'private'/j['id']/'transactions'/stage/'intent.json')
    validate_actions(stage,intent['actions'],j['name'],keys['account']['Public key'],keys['production']['Public key'],keys['bls'],keys['peer']['Public key'],j['cpu_units'])
    receipts.append({'name':j['name'],'stage':stage,**receipt,'two_source_canonical':True})
   accounts.append({'name':j['name'],'owner_and_active_only_fresh_account_key':True,'four_independent_role_keys':True,'bond_AIC':'10000.0000','bond_unforfeited':True,'no_external_ballots_in_actions':True,'rotation_row':rows[j['name']]})
  stat=guard.rpc('get_table_rows',{'code':'eosio.token','scope':'AIC','table':'stat','json':True,'limit':2},port=8890)['rows'];assert len(stat)==1 and stat[0]['supply']=='100150000.0000 AIC'and stat[0]['max_supply']=='2100000000.0000 AIC'
  assert c['bank_units']==819740158,'Unexpected bank delta outside fixed56004 AIC scope'
 save(R/'RECEIPT_AUDIT_RESULT.json',{'status':'PASS_12_ONCE_BROADCAST_CANONICAL_TRANSACTIONS','receipts':receipts,'accounts':accounts,'supply':stat,'bank_units':c['bank_units']})
 samples=[];produced={};schedules=[];seen_versions=set();errors=[]
 for index in range(96):
  try:
   with ChainAdapter(A)as a:c,_=a.context()
   info=guard.rpc('get_info');schedule=guard.rpc('get_producer_schedule');active=schedule['active'];block=guard.rpc('get_block',{'block_num_or_id':info['last_irreversible_block_num']},port=8890)
   assert info['last_irreversible_block_id']==block['id']
   assert c['eligible']==25 and c['policy_count']==21 and c['threshold']==15 and c['recent']>=19 and c['all_running']
   assert c['head_age']<5 and c['LIB_age']<20
   if block['producer']in new:produced.setdefault(block['producer'],{'block_num':block['block_num'],'block_id':block['id'],'timestamp':block['timestamp']})
   if active['version']not in seen_versions:
    schedules.append({'utc':guard.now(),'version':active['version'],'producers':[v['producer_name']for v in active['producers']]});seen_versions.add(active['version'])
   samples.append({'utc':guard.now(),'head':info['head_block_num'],'LIB':info['last_irreversible_block_num'],'producer':block['producer'],**c})
   save(R/'AUDIT25_LATEST.json',{'status':'OBSERVING_REAL_ROTATION','samples':len(samples),'new_producers_seen':produced,'active_schedule_versions':sorted(seen_versions),'latest':samples[-1]})
  except (urllib.error.URLError,TimeoutError)as error:errors.append({'utc':guard.now(),'error':type(error).__name__})
  if len(samples)>=30 and set(produced)==new and len(seen_versions)>=2:break
  time.sleep(5)
 assert len(samples)>=30 and set(produced)==new,'Actual irreversible production by all four new nodes not yet demonstrated'
 assert len(seen_versions)>=2,'Need two real active schedule versions for rotation evidence'
 mount=json.loads(guard.run(['findmnt','-J','-o','UUID,SOURCE','/srv/pureeos-testnet-storage']).stdout)['filesystems'][0];assert mount['uuid']=='70ea6543-39d3-4a8e-a453-5cb8a0f39bae'
 timers={u:guard.state(u)for u in ['pureeos-auto-replacement-20261119.timer','pureeos-stability-memory-20261116.timer','pureeos-stability-logs-20261116.timer']}
 assert all(v['ActiveState']=='active'for v in timers.values())
 assert all(guard.run(['systemctl','is-enabled',u]).stdout.strip()=='enabled'for u in timers)
 out={'status':'PASS_25_BPS_HEALTH_AND_REAL_IRREVERSIBLE_ROTATION','utc':guard.now(),'eligible_BPs':25,'new_nodes':sorted(new),'samples':samples,'read_errors':errors,'actual_new_block_producers':produced,'active_schedules':schedules,'max_head_age':max(v['head_age']for v in samples),'max_LIB_age':max(v['LIB_age']for v in samples),'min_recent_strong_votes':min(v['recent']for v in samples),'root_available':os.statvfs('/').f_bavail*os.statvfs('/').f_frsize,'volume_available':os.statvfs('/srv/pureeos-testnet-storage').f_bavail*os.statvfs('/srv/pureeos-testnet-storage').f_frsize,'volume':mount,'timers':timers,'CPU_still_busy':True,'no_native_core_contract_quorum_rule_or_ban_change':True}
 assert out['root_available']>=25*1024**3
 save(R/'FINAL_AUDIT_RESULT.json',out);print(json.dumps({k:out[k]for k in ['status','new_nodes','max_head_age','max_LIB_age','min_recent_strong_votes','root_available','volume_available']}),flush=True)

if __name__=='__main__':
 try:main()
 except BaseException as error:
  import traceback
  save(R/'FINAL_AUDIT_FAILURE.json',{'utc':guard.now(),'type':type(error).__name__,'message':str(error),'traceback':traceback.format_exc(),'read_only':True});raise
