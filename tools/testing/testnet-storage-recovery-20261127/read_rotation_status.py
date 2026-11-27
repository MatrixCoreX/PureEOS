from pathlib import Path
import json,sys,urllib.request
G=Path('/opt/pureeos-testnet-stall-recovery-20261116-r1');sys.path.insert(0,str(G));import stability_guard as g
R=Path('/opt/pureeos-storage-recovery-20261127-r1');names=[j['name']for j in json.loads((R/'RESTORE25_RESULT.json').read_text())['replacements']]
rows=g.rows();schedule=g.rpc('get_producer_schedule');f=g.rpc('get_finalizer_info')
o={'utc':g.now(),'rows':{n:rows[n]for n in names},'schedule':schedule,'active_finalizers':[x['description']for x in f['active_finalizer_policy']['finalizers']],'audit_latest':json.loads((R/'AUDIT25_LATEST.json').read_text())}
source=Path('/opt/pureeos-devnet-20261105-r1/companions/rotation_api.py').read_text();o['rotation_companion_source']=source
print(json.dumps(o))
