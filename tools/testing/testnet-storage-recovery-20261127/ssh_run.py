"""Send only explicitly selected new-case source to the existing TEST host."""
from pathlib import Path
import json
import subprocess
import sys

D = Path(__file__).resolve().parent
S = D.parents[1]/'release-work-20261102/cheap-vps-35bp-history-r1'
source = Path(sys.argv[1]).resolve()
assert source.parent == D
output = D/sys.argv[2]
assert not output.exists(), 'Inspect an existing call result before repeating this operation'
args = ['ssh','-i',str(S/'ssh-key'),'-o','IdentitiesOnly=yes','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(S/'known_hosts'),'-o','ConnectTimeout=15','-o','ServerAliveInterval=10','-o','ServerAliveCountMax=3','root@66.245.194.132','python3','-']
p = subprocess.run(args,input=source.read_bytes(),capture_output=True,timeout=240)
output.write_bytes(p.stdout);output.with_suffix(output.suffix+'.stderr').write_bytes(p.stderr)
print(json.dumps({'exit':p.returncode,'public_output':str(output),'stdout_bytes':len(p.stdout),'stderr_bytes':len(p.stderr)}))
assert p.returncode == 0, 'Inspect retained failure; never repeat a completed mutation blindly'
