from pathlib import Path
import urllib.request,json,subprocess
base='http://127.0.0.1:9200'
def read(path):
 with urllib.request.urlopen(base+path,timeout=15)as r:return json.load(r)
o={'backend':read('/'),'indices':read('/_cat/indices?format=json&h=index,docs.count,store.size,health'),'index_settings':read('/_settings/index.refresh_interval,index.number_of_shards?flat_settings=true&include_defaults=true'),'container':subprocess.run(['docker','inspect','--format','{{.Name}} {{.Config.Image}} {{.HostConfig.NanoCpus}} {{.HostConfig.CpuShares}}','a82b52aaea180b02c70aafbe6dc0f21e22ad7ed808eb640c489915eaf9fdbd4a'],capture_output=True,text=True,timeout=15).stdout}
print(json.dumps(o))
