"""Explicit one-off restoration to25; four fresh jobs, canonical receipts only.

Uses existing reviewed per-stage guards (CPU PSI <=90, native21/15 and >=19
fresh strong votes). Normal automatic admission/hourly/daily limits are not
modified. No completed job, signature or broadcast is repeated.
"""
from pathlib import Path
import contextlib,datetime,fcntl,json,os,signal,socket,sys,time,urllib.error
sys.dont_write_bytecode=True
R=Path('/opt/pureeos-storage-recovery-20261127-r1')
A=Path('/opt/pureeos-testnet-cpu-stability-20261119-r1')
G=Path('/opt/pureeos-testnet-stall-recovery-20261116-r1')
sys.path.insert(0,str(A));sys.path.insert(0,str(G))
from replacement_chain import ChainAdapter,guard
from replacement_policy import validate_job,similar_name,job_id,FUND_UNITS,RAM_UNITS
from replacement_store import load,save
from auto_replacement import progress

OWNERS=['openaimodels','anthropiclab','genevacernai','stabilityhub']
CAP_NODES=4
CAP_UNITS=4*(FUND_UNITS+RAM_UNITS)
TIMER='pureeos-auto-replacement-20261119.timer'

def validate_scope(jobs):
    selected=[j for j in jobs if j['replaces']in OWNERS]
    assert len(selected)<=CAP_NODES
    assert len({j['replaces']for j in selected})==len(selected)
    assert sum(j['reserved_units']for j in selected)<=CAP_UNITS
    for j in selected:validate_job(j)
    return selected

@contextlib.contextmanager
def native_lock():
    f=(G/'native-operation.lock').open('a')
    try:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:f.close()

def jobs():return[load(p)for p in sorted((A/'jobs').glob('*/STATE.json'))]

def cpu_pressure60():
    return float(next(x.split('=')[1]for x in Path('/proc/pressure/cpu').read_text().splitlines()[0].split()if x.startswith('avg60=')))

def qualify_window():
    samples=[]
    for index in range(7):
        assert cpu_pressure60()<=90,'CPU wait must remain lightweight before full trust/context reads'
        with ChainAdapter(A)as adapter:
            adapter.trust_checks(retire=False);c,_=adapter.context()
        assert c['policy_count']==21 and c['threshold']==15 and c['recent']>=19
        assert c['head_age']<2 and c['LIB_age']<5 and c['all_running']
        assert c['cpu_pressure60']<=90 and c['RAM']>=1024**3 and c['swap_free']>=8*1024**3
        assert c['disk']>=25*1024**3 and c['bank_units']>=FUND_UNITS+RAM_UNITS+5000000
        samples.append({'utc':guard.now(),**c})
        if index<6:time.sleep(5)
    save(R/'RESTORE25_LAST_HEALTH_WINDOW.json',{'status':'PASS_30SEC_NATIVE_HEALTH_WINDOW','samples':samples,'normal_auto_CPU80_threshold_unchanged':True,'one_off_user_request_uses_existing_stage_CPU90_guard':True})

def reserve(owner,state):
    known=jobs();validate_scope(known)
    existing=[j for j in known if j['replaces']==owner]
    if existing:
        assert len(existing)==1
        return existing[0]
    assert len(validate_scope(known))<CAP_NODES and len(known)<10
    with ChainAdapter(A)as adapter:
        adapter.trust_checks(retire=False);context,retired=adapter.context()
        assert context['eligible']<25
        records=[v for v in retired if v['owner']==owner];assert len(records)==1
        ban=records[0];identifier=job_id(owner,ban['ban_block_id'])
        name=None
        for ordinal in range(31**2):
            candidate=similar_name(owner,ordinal)
            if adapter.account_absent(candidate)and all(j['name']!=candidate for j in known):name=candidate;break
        assert name is not None
        job={'id':identifier,'replaces':owner,'name':name,'stage':'RESERVED','created_utc':guard.now(),'reserved_units':FUND_UNITS+RAM_UNITS,'ban_block_num':ban['ban_block_num'],'ban_block_id':ban['ban_block_id'],'cpu_units':1000100+len(known),'ordinal':len(known),'authorization_case':str(R),'one_off_scope':'Explicit user requests restoration to25 eligibleBPs; maximum4 fresh replacements/56004AIC'}
        validate_job(job);validate_scope(known+[job]);adapter.verify_original_ban(job)
        # Persist the exact reservation in the new case before keys or accounts.
        state['reservations'][owner]=job;save(R/'RESTORE25_STATE.json',state)
        assert not(A/'jobs'/identifier/'STATE.json').exists()
        save(A/'jobs'/identifier/'STATE.json',job)
        return job

def wait_record(status,**data):
    save(R/'RESTORE25_LATEST.json',{'utc':guard.now(),'status':status,**data})

def main():
    os.umask(0o077)
    instance=(R/'restore25-worker.lock').open('a')
    fcntl.flock(instance,fcntl.LOCK_EX|fcntl.LOCK_NB)
    assert not(R/'RESTORE25_RESULT.json').exists(),'Completed one-off restoration must not be repeated'
    start=time.monotonic()
    while True:
        if(R/'COLD_MIGRATION_FAILURE.json').exists():raise RuntimeError('Cold migration needs positive reconciliation first')
        available=os.statvfs('/').f_bavail*os.statvfs('/').f_frsize
        done=[]
        for p in sorted((R/'cold-events').glob('*/STATE.json')):
            event=load(p)
            if event['phase']=='COMPLETE':done.append(event)
        if available>=30*1024**3 and len(done)>=14:
            volume=Path('/srv/pureeos-testnet-storage')
            mount=json.loads(guard.run(['findmnt','-J','-o','UUID,SOURCE',str(volume)]).stdout)['filesystems'][0]
            assert mount['uuid']=='70ea6543-39d3-4a8e-a453-5cb8a0f39bae'
            for event in done:
                source=Path(event['source']);target=Path(event['destination'])
                assert os.path.ismount(source)and source.stat().st_dev==volume.stat().st_dev
                assert source.stat().st_ino==target.stat().st_ino and event['source_proof']==event['copied_proof']
            save(R/'RESTORE25_STORAGE_READINESS.json',{'status':'PASS_VERIFIED_COLD_CHECKPOINT_AND_30GiB_RESERVE','utc':guard.now(),'completed_cold_trees':len(done),'root_available':available,'verified_tree_roots':[e['source']for e in done],'remaining_archive_runs_concurrently_at_existing_bounded_priority':True})
            break
        assert time.monotonic()-start<4*3600,'Verified capacity wait exceeded fourhours'
        wait_record('WAIT_VERIFIED_30GiB_CHECKPOINT',completed_trees=len(done),root_available=available);time.sleep(10)
    expected=load(R/'RESTORE_SOURCE_PINS.json')
    for filename,sha in expected.items():assert guard.sha(A/filename)==sha,'Existing reviewed helper source changed'
    while True:
        try:
            with native_lock():
                prior=load(R/'RESTORE25_STATE.json')
                if prior is None:
                    prior={'status':'ACTIVE_EXPLICIT_ONE_OFF_RESTORE25','utc':guard.now(),'initial_jobs':[j['id']for j in jobs()],'owners':OWNERS,'max_new_nodes':CAP_NODES,'max_reserved_units':CAP_UNITS,'reservations':{},'completed':[]}
                    save(R/'RESTORE25_STATE.json',prior)
                assert prior['owners']==OWNERS and prior['max_reserved_units']==CAP_UNITS
                guard.run(['systemctl','stop',TIMER],10)
            break
        except BlockingIOError:wait_record('WAIT_OTHER_NATIVE_OPERATION');time.sleep(5)
    for owner in OWNERS:
        existing=[j for j in jobs()if j['replaces']==owner]
        assert len(existing)<=1
        if existing and existing[0]['stage']=='COMPLETE':continue
        with ChainAdapter(A)as adapter:context,_=adapter.context()
        if context['eligible']>=25:break
        # An existing immutable job already passed admission; its original per-stage guards still run.
        if not existing:
            # Only a genuinely new reservation needs another admission window.
            while True:
                try:
                    with native_lock():qualify_window()
                    break
                except BlockingIOError:wait_record('WAIT_OTHER_NATIVE_OPERATION_BEFORE_WINDOW');time.sleep(5)
                except (AssertionError,urllib.error.URLError,socket.timeout,TimeoutError):
                    wait_record('WAIT_REAL_HOST_AND_NATIVE_HEALTH_BEFORE_NEW_IDENTITY',owner=owner);time.sleep(15)
        while True:
            try:
                with native_lock():
                    prior=load(R/'RESTORE25_STATE.json')
                    # Reuse a persisted reservation if interrupted before job publication.
                    if owner in prior['reservations']and not(A/'jobs'/prior['reservations'][owner]['id']/'STATE.json').exists():
                        j=prior['reservations'][owner];validate_job(j);save(A/'jobs'/j['id']/'STATE.json',j)
                    job=reserve(owner,prior)
                break
            except BlockingIOError:time.sleep(5)
        deadline=time.monotonic()+3600
        while True:
            assert time.monotonic()<deadline,'One fresh job exceeded onehour; inspect original packets, never replay'
            if cpu_pressure60()>90:
                wait_record('WAIT_CPU_HEADROOM_LIGHTWEIGHT_NO_SYSTEMD_OR_TRUST_SCAN',owner=owner,name=job['name'],CPU_PSI60=cpu_pressure60())
                time.sleep(30);continue
            try:
                with native_lock():
                    job=load(A/'jobs'/job['id']/'STATE.json');validate_scope(jobs())
                    with ChainAdapter(A)as adapter:result=progress(adapter,A,job)
                    current=load(A/'jobs'/job['id']/'STATE.json')
                    wait_record('PROGRESS_ONE_FRESH_REPLACEMENT',owner=owner,name=current['name'],stage=current['stage'],result=result)
                    if current['stage']=='COMPLETE':
                        prior=load(R/'RESTORE25_STATE.json')
                        if current['id']not in prior['completed']:prior['completed'].append(current['id'])
                        save(R/'RESTORE25_STATE.json',prior)
                        print(json.dumps({'status':'ONE_FRESH_REPLACEMENT_COMPLETE','old':owner,'new':current['name']}),flush=True)
                        break
            except BlockingIOError:wait_record('WAIT_OTHER_NATIVE_OPERATION',owner=owner)
            except (urllib.error.URLError,socket.timeout,TimeoutError)as error:
                wait_record('WAIT_PUBLIC_READ_OR_FRESH_BOOTSTRAP',owner=owner,error=type(error).__name__)
            except RuntimeError as error:
                if str(error).startswith(('WAIT_','Fresh native quorum','Preserve host resource headroom','Reconcile an unfinished memory operation first')):wait_record('WAIT_SAME_PERSISTED_JOB_HEALTH',owner=owner,reason=str(error))
                else:raise
            time.sleep(15)
        time.sleep(20)
    with ChainAdapter(A)as adapter:
        context,_=adapter.context();adapter.trust_checks(retire=False)
    assert context['eligible']==25 and context['policy_count']==21 and context['threshold']==15 and context['recent']>=19 and context['all_running']
    selected=validate_scope(jobs());assert len(selected)<=4 and all(j['stage']=='COMPLETE'for j in selected)
    result={'status':'PASS_EXPLICIT_RESTORATION_25_ELIGIBLE_BPS','utc':guard.now(),'context':context,'replacements':[{k:j[k]for k in ['id','replaces','name','stage','reserved_units','create_receipt','fund_receipt','register_receipt']}for j in selected],'max_one_off_bank_debit_AIC':'56004.0000','normal_automatic_limits_unchanged':True,'no_unban_or_quorum_change':True,'timer_restored_by_ExecStopPost':True}
    save(R/'RESTORE25_RESULT.json',result);wait_record(result['status'],eligible=25);print(json.dumps(result),flush=True)

if __name__=='__main__':
    try:main()
    except BaseException as error:
        import traceback
        save(R/'RESTORE25_FAILURE.json',{'utc':guard.now(),'type':type(error).__name__,'message':str(error),'traceback':traceback.format_exc(),'no_automatic_resign_rebroadcast_or_db_reset':True})
        raise
