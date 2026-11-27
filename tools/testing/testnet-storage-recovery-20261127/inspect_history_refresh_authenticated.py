from pathlib import Path
import urllib.request,json,subprocess,base64
base='http://127.0.0.1:9200'
container='a82b52aaea180b02c70aafbe6dc0f21e22ad7ed808eb640c489915eaf9fdbd4a'
x=json.loads(subprocess.run(['docker','inspect',container],capture_output=True,text=True,check=True,timeout=15).stdout)[0]
env=dict(v.split('=',1)for v in x['Config']['Env']if'='in v)
password=env.get('ELASTIC_PASSWORD');assert password and 'elasticsearch'in x['Config']['Image']
header={'Authorization':'Basic '+base64.b64encode(('elastic:'+password).encode()).decode()}

def read(path):
 with urllib.request.urlopen(urllib.request.Request(base+path,headers=header),timeout=15)as r:return json.load(r)
o={'backend':read('/'),'indices':read('/_cat/indices?format=json&h=index,docs.count,store.size,health'),'index_settings':read('/_settings/index.refresh_interval,index.number_of_shards?flat_settings=true&include_defaults=true'),'container':subprocess.run(['docker','inspect','--format','{{.Name}} {{.Config.Image}} {{.HostConfig.NanoCpus}} {{.HostConfig.CpuShares}}','a82b52aaea180b02c70aafbe6dc0f21e22ad7ed808eb640c489915eaf9fdbd4a'],capture_output=True,text=True,timeout=15).stdout}
print(json.dumps(o))
