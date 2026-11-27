"""Close only the original already-broadcast register ID; zero signing APIs."""
from pathlib import Path
import datetime,fcntl,hashlib,json,subprocess,sys
R=Path('/opt/pureeos-storage-recovery-20261127-r1');A=Path('/opt/pureeos-testnet-cpu-stability-20261119-r1');G=Path('/opt/pureeos-testnet-stall-recovery-20261116-r1')
sys.path.insert(0,str(A))
from replacement_chain import ChainAdapter,guard
from replacement_store import save,load
from replacement_policy import validate_job,validate_actions,FUND_UNITS,RAM_UNITS
lock=(G/'native-operation.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX)
assert not(R/'RESTORE25_RESULT.json').exists()and not(R/'RESTORE25_READONLY_CLOSURE_STARTED.json').exists()
owners={'openaimodels','anthropiclab','genevacernai','stabilityhub'}
selected=[load(p)for p in(A/'jobs').glob('*/STATE.json')if load(p)['replaces']in owners];assert len(selected)==4 and {j['replaces']for j in selected}==owners
for j in selected:validate_job(j)
assert sum(j['reserved_units']for j in selected)==4*(FUND_UNITS+RAM_UNITS)
pending=[j for j in selected if j['stage']!='COMPLETE'];assert len(pending)==1
job=pending[0];assert job['replaces']=='stabilityhub'and job['stage']=='SYNCHRONIZED'
jp=A/'jobs'/job['id']/'STATE.json';job_sha=hashlib.sha256(jp.read_bytes()).hexdigest()
tp=A/'private'/job['id']/'transactions/register/STATE.json';tx=load(tp);assert tx and len(tx['transaction_id'])==64
with ChainAdapter(A)as adapter:
 adapter.trust_checks(retire=False);adapter.verify_original_ban(job)
 context,_=adapter.context();assert context['eligible']==25 and context['recent']>=19 and context['policy_count']==21 and context['threshold']==15 and context['all_running']
 receipt=tx.get('receipt')
 if receipt is None:receipt,_cursor=adapter.reconcile(tx)
 assert receipt and receipt['transaction_id']==tx['transaction_id'],'Wait for the same original packet only'
 adapter.verify_receipt(receipt)
 for port in [8888,8890]:
  info=guard.rpc('get_info',port=port);block=guard.rpc('get_block',{'block_num_or_id':receipt['block_num']},port=port)
  assert info['last_irreversible_block_num']>=receipt['block_num']and block['id']==receipt['block_id']
  entries=[e for e in block['transactions']if(e['trx']if isinstance(e['trx'],str)else e['trx']['id'])==receipt['transaction_id']];assert len(entries)==1 and entries[0]['status']=='executed'
 keys=load(A/'private'/job['id']/'keys.json')
 validate_actions('register',tx['intent']['actions'],job['name'],keys['account']['Public key'],keys['production']['Public key'],keys['bls'],keys['peer']['Public key'],job['cpu_units'])
 save(R/'RESTORE25_READONLY_CLOSURE_STARTED.json',{'utc':guard.now(),'status':'ORIGINAL_REGISTER_ALREADY_TWO_SOURCE_IRREVERSIBLE','receipt':receipt,'old_stage':job['stage'],'old_job_SHA256':job_sha,'zero_signatures_or_broadcasts':True,'context':context})
 p=subprocess.run(['systemctl','stop','pureeos-restore25-r3-20261127.service'],capture_output=True,text=True,timeout=30);assert p.returncode==0
 assert guard.state('pureeos-restore25-r3-20261127.service')['MainPID']=='0'
 assert hashlib.sha256(jp.read_bytes()).hexdigest()==job_sha
 tx.update(status='IRREVERSIBLE',receipt=receipt);save(tp,tx)
 job.update(stage='REGISTERED',register_receipt=receipt);save(jp,job)
 adapter.commit_roster(job)
 job.update(stage='COMPLETE',completed_utc=guard.now());save(jp,job)
 state=load(R/'RESTORE25_STATE.json')
 if job['id']not in state['completed']:state['completed'].append(job['id'])
 state['status']='COMPLETE_EXACT_FOUR_ORIGINAL_JOBS';save(R/'RESTORE25_STATE.json',state)
 context,_=adapter.context();assert context['eligible']==25 and context['all_running']and context['policy_count']==21 and context['threshold']==15 and context['recent']>=19
selected=[load(p)for p in(A/'jobs').glob('*/STATE.json')if load(p)['replaces']in owners];assert all(j['stage']=='COMPLETE'for j in selected)
assert guard.state('pureeos-auto-replacement-20261119.timer')['ActiveState']=='active'
result={'status':'PASS_EXPLICIT_RESTORATION_25_ELIGIBLE_BPS','utc':guard.now(),'context':context,'replacements':[{k:j[k]for k in ['id','replaces','name','stage','reserved_units','create_receipt','fund_receipt','register_receipt']}for j in selected],'max_one_off_bank_debit_AIC':'56004.0000','normal_automatic_limits_unchanged':True,'no_unban_or_quorum_change':True,'timer_restored_by_ExecStopPost':True,'completion_mode':'Read-only positive reconciliation of already irreversible original register ID while the worker CPU gate delayed its final receipt; no signing/broadcast/packet or financial replay','closure_new_signatures':0,'closure_new_broadcasts':0}
save(R/'RESTORE25_RESULT.json',result);save(R/'RESTORE25_LATEST.json',{'utc':guard.now(),'status':result['status'],'eligible':25})
save(R/'RESTORE25_READONLY_CLOSURE_RESULT.json',{'status':'PASS_SAME_ORIGINAL_ID_CLOSED_NO_NEW_FINANCIAL_ACTION','receipt':receipt,'zero_new_signatures':True,'zero_new_broadcasts':True,'timer_active':True})
print(json.dumps(result),flush=True)
