"""One reversible SQL index; canonical rows and metric definitions unchanged."""
from pathlib import Path
import datetime,json,os,sqlite3
R=Path('/opt/pureeos-storage-recovery-20261127-r1')
DB=Path('/opt/pureeos-devnet-20261105-r1/observed-block-statistics/canonical-receipts.sqlite')
NAME='block_peak_receipts_height_20261127'
assert not(R/'PEAK_INDEX_STARTED.json').exists()
assert DB.is_file()and not DB.is_symlink()
db=sqlite3.connect(DB,timeout=30,isolation_level=None)
db.execute('PRAGMA busy_timeout=30000');db.execute('PRAGMA cache_size=-4096');db.execute('PRAGMA temp_store=FILE')
assert db.execute('PRAGMA journal_mode').fetchone()[0]=='wal'
chain=json.loads(db.execute("SELECT v FROM state WHERE k='chain_id'").fetchone()[0]);assert chain=='09f10e504b67f8c6fd519c8d310c8285172c1c603461d97e612ba0f6380de532'
cursor=json.loads(db.execute("SELECT v FROM state WHERE k='cursor'").fetchone()[0]);assert cursor>0
assert db.execute('SELECT COUNT(*),MIN(height),MAX(height) FROM blocks WHERE height<=?',(cursor,)).fetchone()==(cursor,1,cursor)
sql='SELECT height,id,time,receipts FROM blocks WHERE height<=? ORDER BY receipts DESC,height DESC LIMIT 1'
before=db.execute(sql,(cursor,)).fetchone();before_plan=db.execute('EXPLAIN QUERY PLAN '+sql,(cursor,)).fetchall()
existing=db.execute('SELECT name,sql FROM sqlite_master WHERE type=\'index\'').fetchall()
assert not any(x[0]==NAME for x in existing)
with(R/'PEAK_INDEX_STARTED.json').open('x')as f:json.dump({'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'DB':str(DB),'index':NAME,'fixed_irreversible_height':cursor,'peak_before':before,'query_plan_before':before_plan,'original_indices':existing},f);f.flush();os.fsync(f.fileno())
db.execute('CREATE INDEX '+NAME+' ON blocks(receipts DESC,height DESC)')
after=db.execute(sql,(cursor,)).fetchone();after_plan=db.execute('EXPLAIN QUERY PLAN '+sql,(cursor,)).fetchall()
assert after==before and any(NAME in str(x)for x in after_plan)
assert db.execute('SELECT COUNT(*),MIN(height),MAX(height) FROM blocks WHERE height<=?',(cursor,)).fetchone()==(cursor,1,cursor)
result={'status':'PASS_REVERSIBLE_PEAK_INDEX_SAME_CANONICAL_RESULTS','utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'index':NAME,'fixed_height':cursor,'canonical_prefix_count_verified':cursor,'peak_before':before,'peak_after':after,'query_plan_before':before_plan,'query_plan_after':after_plan,'no_observation_rows_modified':True,'metric_source_unchanged':True}
(R/'PEAK_INDEX_RESULT.json').write_text(json.dumps(result,indent=2)+'\n');db.close();print(json.dumps(result),flush=True)
