"""One authorized 80 GB HDD volume, same TEST host, live attachment only."""
from pathlib import Path
import ast,datetime,json,os,sys,time,urllib.request,urllib.error

D=Path(__file__).resolve().parent
INSTANCE='d6daadff-285c-4074-ba1b-edd6660f1021'
LABEL='pureeos-testnet-storage-20261127-r1'
STATE=D/'CLOUD_VOLUME.json'
source=D.parents[1]/'release-work-20261025/tps-baremetal-single-node-1/cloud_control.py'
function=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.FunctionDef)and n.name=='api')
namespace={'Path':Path,'json':json,'urllib':urllib}
exec(compile(ast.Module(body=[function],type_ignores=[]),'existing_credential_api_function_only','exec'),namespace)

def api(method,path,data=None):
    if method=='GET':assert path.startswith(('instances/'+INSTANCE,'blocks','regions'))
    elif method=='POST'and path=='blocks':assert data=={'region':'man','size_gb':80,'label':LABEL,'block_type':'storage_opt'}
    elif method=='POST'and STATE.exists()and path=='blocks/'+load()['volume']['id']+'/attach':assert data=={'instance_id':INSTANCE,'live':True}
    else:raise ValueError('Cloud action outside authorized single-volume scope')
    return namespace['api'](method,path,data)

def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(x):
    temp=STATE.with_suffix('.tmp')
    with temp.open('w')as f:json.dump(x,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
    temp.replace(STATE)
def load():return json.loads(STATE.read_text())
def public(v):return{k:v.get(k)for k in ['id','label','region','size_gb','block_type','status','attached_to_instance','cost','date_created','mount_id']}
def verify(v):
    assert v['label']==LABEL and v['region']=='man'and v['block_type']=='storage_opt'and v['size_gb']==80
    assert 0<float(v['cost'])<=2.0
    assert v.get('attached_to_instance')in['',None,INSTANCE]
def instance():
    i=api('GET','instances/'+INSTANCE)['instance']
    assert i['main_ip']=='66.245.194.132'and i['region']=='man'and i['plan']=='vc2-4c-8gb'and i['power_status']=='running'
    return i

mode=sys.argv[1]
if mode=='create':
    cleanup=json.loads((D/'BANNED_CLEANUP_RESULT.json').read_text())
    assert cleanup['status']=='PASS_FRESH_BANNED_ONLY_CLEANUP'and cleanup['root_still_below_replacement_25GiB']
    instance()
    if STATE.exists():verify(load()['volume']);raise SystemExit('Existing volume state: use status, never create again')
    listing=api('GET','blocks?per_page=100');assert listing.get('meta',{}).get('total',len(listing['blocks']))<=100
    assert not[v for v in listing['blocks']if v['label']==LABEL]
    marker=D/'CLOUD_CREATE_STARTED.json';assert not marker.exists(),'Reconcile unique label before any create retry'
    with marker.open('x')as f:
        json.dump({'utc':now(),'label':LABEL,'instance':INSTANCE,'before_ids':[v['id']for v in listing['blocks']],'max_monthly_USD':2.0},f);f.flush();os.fsync(f.fileno())
    try:volume=api('POST','blocks',{'region':'man','size_gb':80,'label':LABEL,'block_type':'storage_opt'})['block']
    except Exception:
        found=[v for v in api('GET','blocks?per_page=100')['blocks']if v['label']==LABEL]
        if len(found)!=1:raise
        volume=found[0]
    verify(volume);assert volume['id']not in[v['id']for v in listing['blocks']]
    save({'status':'CREATED_NOT_ATTACHED','utc':now(),'instance_id':INSTANCE,'volume':public(volume),'monthly_USD':float(volume['cost']),'create_attempts':1,'original_volumes_untouched':True})
elif mode=='attach':
    state=load();verify(state['volume']);instance();identifier=state['volume']['id']
    for attempt in range(45):
        volume=api('GET','blocks/'+identifier)['block'];verify(volume)
        if volume['status']=='active':break
        time.sleep(2)
    else:raise RuntimeError('Created volume not yet active; poll only, never recreate')
    if volume.get('attached_to_instance')!=INSTANCE:
        marker=D/'CLOUD_ATTACH_STARTED.json';assert not marker.exists(),'Reconcile original live attach request'
        with marker.open('x')as f:json.dump({'utc':now(),'volume_id':identifier,'instance_id':INSTANCE,'live':True},f);f.flush();os.fsync(f.fileno())
        try:api('POST','blocks/'+identifier+'/attach',{'instance_id':INSTANCE,'live':True})
        except Exception:
            current=api('GET','blocks/'+identifier)['block']
            if current.get('attached_to_instance')!=INSTANCE:raise
    for attempt in range(45):
        volume=api('GET','blocks/'+identifier)['block'];verify(volume)
        if volume.get('attached_to_instance')==INSTANCE:break
        time.sleep(2)
    else:raise RuntimeError('Original attachment pending; read-only reconciliation required')
    state.update(status='PASS_ONE_VOLUME_LIVE_ATTACHED',attached_utc=now(),volume=public(volume),attach_attempts=1,live_attach=True);save(state)
elif mode=='status':
    state=load();volume=api('GET','blocks/'+state['volume']['id'])['block'];verify(volume)
    state.update(last_observed_utc=now(),volume=public(volume));save(state)
else:raise ValueError('Unsupported cloud action')
print(json.dumps(load(),ensure_ascii=False,indent=2))
