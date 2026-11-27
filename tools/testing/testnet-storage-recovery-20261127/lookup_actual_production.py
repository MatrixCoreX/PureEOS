from pathlib import Path
import subprocess,json,base64,urllib.request,sys
R=Path('/opt/pureeos-storage-recovery-20261127-r1');A=Path('/opt/pureeos-testnet-cpu-stability-20261119-r1');sys.path.insert(0,str(A));from replacement_chain import guard
x=json.loads(subprocess.run(['docker','inspect','pureeos-devnet-history-elasticsearch'],capture_output=True,text=True,check=True).stdout)[0];env=dict(v.split('=',1)for v in x['Config']['Env']if'='in v);header={'Authorization':'Basic '+base64.b64encode(('elastic:'+env['ELASTIC_PASSWORD']).encode()).decode(),'Content-Type':'application/json'}
def get(path,data=None):
 q=urllib.request.Request('http://127.0.0.1:9200'+path,data=json.dumps(data).encode()if data is not None else None,headers=header)
 with urllib.request.urlopen(q,timeout=15)as r:return json.load(r)
result=json.loads((R/'RESTORE25_RESULT.json').read_text());proofs={};missing=[]
for job in result['replacements']:
 name=job['name'];data=get('/aic-block-v1/_search',{'size':1,'query':{'bool':{'filter':[{'term':{'producer':name}},{'range':{'block_num':{'gte':job['register_receipt']['block_num']}}}]}},'sort':[{'block_num':'desc'}],'_source':['block_num','block_id','producer','@timestamp']})
 hits=data['hits']['hits']
 if not hits:missing.append(name);continue
 n=hits[0]['_source']['block_num'];blocks=[]
 for port in [8888,8890]:
  info=guard.rpc('get_info',port=port);assert info['chain_id']==guard.CHAIN and info['last_irreversible_block_num']>=n
  b=guard.rpc('get_block',{'block_num_or_id':n},port=port);assert b['producer']==name;blocks.append(b)
 assert blocks[0]['id']==blocks[1]['id']
 proofs[name]={'block_num':n,'block_id':blocks[0]['id'],'timestamp':blocks[0]['timestamp'],'producer':name,'two_source_native_canonical_irreversible':True,'search_used_only_for_discovery':True,'registered_at':job['register_receipt']['block_num']}
o={'status':'READONLY_NATIVE_PRODUCTION_LOOKUP','proofs':proofs,'missing':missing};(R/'ADDITIONAL_PRODUCTION_PROOFS.json').write_text(json.dumps(o,indent=2)+'\n');print(json.dumps(o))
