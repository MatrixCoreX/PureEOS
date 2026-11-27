"""Bounded TEST history search refresh; existing container credential stays local."""
from pathlib import Path
import base64,copy,datetime,hashlib,json,os,re,subprocess,urllib.request,urllib.error
R=Path('/opt/pureeos-storage-recovery-20261127-r1');os.umask(0o077)
def save(p,x):
 t=p.with_suffix('.tmp')
 with t.open('w')as f:json.dump(x,f,indent=2);f.flush();os.fsync(f.fileno())
 t.replace(p)
def refresh_settings(settings):
 result=copy.deepcopy(settings)
 if 'index'in result:
  result['index']['refresh_interval']='5s'
 elif 'index.refresh_interval'in result:result['index.refresh_interval']='5s'
 else:result['refresh_interval']='5s'
 return result

def main():
 container='pureeos-devnet-history-elasticsearch'
 x=json.loads(subprocess.run(['docker','inspect',container],capture_output=True,text=True,check=True,timeout=15).stdout)[0]
 assert x['Name']=='/'+container and x['State']['Running']and 'elasticsearch'in x['Config']['Image']
 env=dict(v.split('=',1)for v in x['Config']['Env']if'='in v);password=env.get('ELASTIC_PASSWORD');assert password
 header={'Authorization':'Basic '+base64.b64encode(('elastic:'+password).encode()).decode(),'Content-Type':'application/json'}
 def api(path,data=None,optional=False):
  request=urllib.request.Request('http://127.0.0.1:9200'+path,headers=header,data=json.dumps(data).encode()if data is not None else None,method='PUT'if data is not None else'GET')
  try:
   with urllib.request.urlopen(request,timeout=30)as r:return json.load(r)
  except urllib.error.HTTPError as error:
   if optional and error.code==404:return {}
   raise RuntimeError('History backend HTTP'+str(error.code))from None
 root=api('/');assert root['cluster_name']=='pureeos-keynet'and root['cluster_uuid']=='ag6S6LYPT2e7uY50dVLxKA'and root['version']['number']=='9.5.5'
 req=urllib.request.Request('http://127.0.0.1:8890/v1/chain/get_info',data=b'{}',headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=10)as r:assert json.load(r)['chain_id']=='09f10e504b67f8c6fd519c8d310c8285172c1c603461d97e612ba0f6380de532'
 settings=api('/aic-*/_settings/index.refresh_interval,index.number_of_shards,index.number_of_replicas?flat_settings=true&include_defaults=true')
 assert settings and len(settings)<=64
 assert all(re.fullmatch(r'aic-(block-v1|action-v1-\d{6}|delta-v1-\d{6}|key-history-v1|abi-v1)',n)for n in settings)
 before_counts={n:api('/'+n+'/_count')['count']for n in settings}
 initial={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'cluster_uuid':root['cluster_uuid'],'indices':settings,'document_counts':before_counts,'desired_refresh':'5s'}
 if not(R/'HISTORY_REFRESH_BEFORE.json').exists():save(R/'HISTORY_REFRESH_BEFORE.json',initial)
 changes=[n for n,v in settings.items()if v['settings'].get('index.refresh_interval',v.get('defaults',{}).get('index.refresh_interval'))!='5s']
 if changes:assert api('/'+','.join(changes)+'/_settings',{'index.refresh_interval':'5s'})['acknowledged']
 template_changes=[]
 legacy=api('/_template/aic*',optional=True)
 for name,template in legacy.items():
  assert name.startswith('aic')and all(p.startswith('aic-')for p in template['index_patterns'])
  before=copy.deepcopy(template);after=copy.deepcopy(template);after['settings']=refresh_settings(after.get('settings',{}))
  if after==before:continue
  backup=R/('history-template-before-'+name+'.json')
  if not backup.exists():save(backup,before)
  assert api('/_template/'+name,after)['acknowledged'];template_changes.append({'kind':'legacy','name':name,'before_SHA256':hashlib.sha256(json.dumps(before,sort_keys=True).encode()).hexdigest()})
 composable=api('/_index_template/aic*',optional=True)
 for record in composable.get('index_templates',[]):
  name=record['name'];before=record['index_template'];assert name.startswith('aic')and all(p.startswith('aic-')for p in before['index_patterns'])
  after=copy.deepcopy(before);target=after.setdefault('template',{});target['settings']=refresh_settings(target.get('settings',{}))
  if after==before:continue
  backup=R/('history-template-before-'+name+'.json')
  if not backup.exists():save(backup,before)
  assert api('/_index_template/'+name,after)['acknowledged'];template_changes.append({'kind':'composable','name':name,'before_SHA256':hashlib.sha256(json.dumps(before,sort_keys=True).encode()).hexdigest()})
 after=api('/aic-*/_settings/index.refresh_interval,index.number_of_shards,index.number_of_replicas?flat_settings=true&include_defaults=true')
 assert set(settings)<=set(after)
 for name,before in settings.items():
  assert after[name]['settings']['index.refresh_interval']=='5s'
  for key in ['index.number_of_shards','index.number_of_replicas']:assert after[name]['settings'][key]==before['settings'][key]
 after_counts={n:api('/'+n+'/_count')['count']for n in settings};assert all(after_counts[n]>=before_counts[n]for n in settings)
 health=api('/_cluster/health');assert health['status']=='green'
 result={'status':'PASS_TEST_HISTORY_REFRESH_5SEC_NO_DATA_OR_SHARD_CHANGE','utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'changed_indices':changes,'index_count':len(settings),'refresh_seconds':5,'prior_refresh_seconds':1,'changed_templates':template_changes,'document_counts_before':before_counts,'document_counts_after':after_counts,'cluster_health':health['status'],'shards_and_replicas_unchanged':True,'credential_exported':False,'native_services_restarted':False,'search_visibility_tradeoff':'New indexed records may take up to5seconds before search refresh; native block/transaction processing unchanged'}
 if not(R/'HISTORY_REFRESH_RESULT.json').exists():save(R/'HISTORY_REFRESH_RESULT.json',result)
 save(R/'HISTORY_REFRESH_LATEST.json',result);print(json.dumps(result),flush=True)
if __name__=='__main__':main()
