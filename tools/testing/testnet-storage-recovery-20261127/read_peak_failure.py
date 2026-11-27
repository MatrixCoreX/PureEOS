from pathlib import Path
import sqlite3,json,subprocess,time
R=Path('/opt/pureeos-storage-recovery-20261127-r1');DB=Path('/opt/pureeos-devnet-20261105-r1/observed-block-statistics/canonical-receipts.sqlite')
d=sqlite3.connect('file:'+str(DB)+'?mode=ro',uri=True,timeout=10)
o={'indices':d.execute("SELECT name,sql FROM sqlite_master WHERE type='index'").fetchall(),'worker_journal':subprocess.run(['journalctl','-u','pureeos-peak-index-20261127.service','-n','35','--no-pager','-o','cat'],capture_output=True,text=True,timeout=15).stdout,'cold_journal':subprocess.run(['journalctl','-u','pureeos-cold-migration-20261127.service','-n','8','--no-pager','-o','cat'],capture_output=True,text=True,timeout=15).stdout}
o['cold_latest']=json.loads((R/'MIGRATION_LATEST.json').read_text());o['utc']=subprocess.run(['date','-u','--iso-8601=seconds'],capture_output=True,text=True).stdout;d.close();print(json.dumps(o))
