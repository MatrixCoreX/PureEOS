"""Compare the entire public statistics result and gap checks."""
from pathlib import Path
import sqlite3,unittest
D=Path(__file__).resolve().parent
old={'__name__':'reference'};new={'__name__':'candidate'}
exec(compile((D/'peak_tps.before.py').read_text(),'reference','exec'),old)
exec(compile((D/'peak_tps.py').read_text(),'candidate','exec'),new)
class Summary(unittest.TestCase):
 def test_ties_future_blocks_empty_and_gaps(self):
  for scenario in ['normal_ties_future','empty','gap']:
   db=sqlite3.connect(':memory:');db.execute('CREATE TABLE blocks(height INTEGER PRIMARY KEY,id TEXT,previous TEXT,time REAL,receipts INTEGER)');db.execute('CREATE INDEX block_time ON blocks(time)');db.execute('CREATE INDEX block_peak_receipts_height_20261127 ON blocks(receipts DESC,height DESC)')
   if scenario!='empty':
    for i in range(1,20):
     if scenario=='gap'and i==5:continue
     db.execute('INSERT INTO blocks VALUES(?,?,?,?,?)',(i,str(i),str(i-1),1000+i,3 if i in [3,8,18] else 0))
   lib=15 if scenario!='empty' else 0;info=dict(chain_id='a'*64,last_irreversible_block_num=lib,head_block_num=lib+1)
   for scope in ['24h','all_time']:
    def result(env):
     try:return ('ok',env['summary'](db,info,lib,1015.0,500,scope))
     except AssertionError as error:return ('assert',str(error))
    with self.subTest(scenario=scenario,scope=scope):self.assertEqual(result(old),result(new))
   db.close()
if __name__=='__main__':unittest.main()
