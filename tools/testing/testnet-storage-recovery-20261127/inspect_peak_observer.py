
from pathlib import Path
import ast,json,re,subprocess
p=Path('/opt/pureeos-devnet-20261105-r1/companions/peak_tps.py');source=p.read_text();assert not re.search(r'PVT_K1_[A-Za-z0-9]+|\b5[HJK][1-9A-HJ-NP-Za-km-z]{45,}',source)
out={'path':str(p),'source':source[:17000],'unit':subprocess.run(['systemctl','cat','pureeos-devnet-companion-observed-peak-20261105.service'],capture_output=True,text=True,timeout=10).stdout}
print(json.dumps(out))
