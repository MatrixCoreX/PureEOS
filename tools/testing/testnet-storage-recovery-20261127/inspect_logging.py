from pathlib import Path
import sys,json,hashlib
A=Path('/opt/pureeos-testnet-cpu-stability-20261119-r1');G=Path('/opt/pureeos-testnet-stall-recovery-20261116-r1');sys.path.insert(0,str(G));import stability_guard as g
rows=g.rows();out=[]
for name,node in g.load('GUARD_NODE_MAP.json').items():
 if rows[name]['banned']:continue
 p=Path(node['config_dir'])/'logging.json';x=json.loads(p.read_text());out.append({'name':name,'PID':g.state(node['unit'])['MainPID'],'logging_SHA256':g.sha(p),'loggers':[{k:l[k]for k in ['name','level','enabled','appenders']if k in l}for l in x.get('loggers',[])]})
x=json.loads((A/'AUTO_RUNTIME_TEMPLATE.json').read_text());out.append({'auto_template_loggers':json.loads(x['logging']).get('loggers')});print(json.dumps({'nodes':out,'CPU':Path('/proc/pressure/cpu').read_text()}))
