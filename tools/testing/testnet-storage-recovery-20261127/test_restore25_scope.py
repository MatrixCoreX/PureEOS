"""Offline budget, duplicate-owner and recovery checks; no host access."""
from pathlib import Path
import ast,copy,json,sys,tempfile,types,unittest
base=Path(__file__).resolve()
helpers=base.parent.parent/'testnet-auto-replacement-20261119'
if not helpers.exists():helpers=base.parents[2]/'release-work-20261119/testnet-cpu-stability-r1'
sys.path.insert(0,str(helpers))
from replacement_policy import validate_job,similar_name,job_id,FUND_UNITS,RAM_UNITS
from replacement_store import save,load
S=Path(__file__).with_name('restore25_worker.py')
body=ast.parse(S.read_text())
selected=[v for v in body.body if isinstance(v,ast.FunctionDef)and v.name in ['validate_scope','reserve']]
E=dict(validate_job=validate_job,similar_name=similar_name,job_id=job_id,FUND_UNITS=FUND_UNITS,RAM_UNITS=RAM_UNITS,
       OWNERS=['openaimodels','anthropiclab','genevacernai','stabilityhub'],CAP_NODES=4,CAP_UNITS=4*(FUND_UNITS+RAM_UNITS),
       save=save,load=load,guard=types.SimpleNamespace(now=lambda:'2026-11-27T03:00:00+00:00'))
exec(compile(ast.Module(body=selected,type_ignores=[]),str(S),'exec'),E)
def job(owner,ordinal=1):
 b='a'*64
 return dict(id=job_id(owner,b),replaces=owner,name=similar_name(owner,0),stage='RESERVED',created_utc='2026-11-27T03:00:00+00:00',reserved_units=FUND_UNITS+RAM_UNITS,ban_block_num=123,ban_block_id=b,cpu_units=1000100+ordinal,ordinal=ordinal)
class Scope(unittest.TestCase):
 def test_four_budget(self):
  self.assertEqual(sum(x['reserved_units']for x in E['validate_scope']([job(n,i)for i,n in enumerate(E['OWNERS'])])),560040000)
 def test_prior_sydney_is_outside_new_budget(self):
  self.assertEqual(E['validate_scope']([job('sydneyunswcs')]),[])
 def test_duplicate_owner_rejected(self):
  with self.assertRaises(AssertionError):E['validate_scope']([job('openaimodels'),job('openaimodels',2)])
 def test_overspend_rejected(self):
  j=job('openaimodels');j['reserved_units']=E['CAP_UNITS']+1
  with self.assertRaises(AssertionError):E['validate_scope']([j])
 def test_changed_ban_binding_rejected(self):
  j=job('openaimodels');j['ban_block_id']='b'*64
  with self.assertRaises(ValueError):E['validate_scope']([j])
 def test_changed_name_rejected(self):
  j=job('openaimodels');j['name']='unrelated111'
  with self.assertRaises(ValueError):E['validate_scope']([j])
 def test_changed_funding_rejected(self):
  j=job('openaimodels');j['reserved_units']+=1
  with self.assertRaises(ValueError):E['validate_scope']([j])
 def test_reuses_completed_job_without_new_adapter(self):
  j=job('openaimodels');j['stage']='COMPLETE';E['jobs']=lambda:[j]
  self.assertIs(E['reserve']('openaimodels',{}),j)
 def test_reservation_persisted_before_job_publication(self):
  with tempfile.TemporaryDirectory()as t:
   E['R']=Path(t)/'case';E['A']=Path(t)/'auto';E['jobs']=lambda:[]
   class Adapter:
    def __init__(self,*a):pass
    def __enter__(self):return self
    def __exit__(self,*a):pass
    def trust_checks(self,retire):assert retire is False
    def context(self):return {'eligible':21},[dict(owner='openaimodels',ban_block_id='a'*64,ban_block_num=123)]
    def account_absent(self,name):return True
    def verify_original_ban(self,j):assert not(E['A']/'jobs'/j['id']/'STATE.json').exists()
   E['ChainAdapter']=Adapter
   state={'reservations':{}};j=E['reserve']('openaimodels',state)
   self.assertEqual(load(E['R']/'RESTORE25_STATE.json')['reservations']['openaimodels'],j)
   self.assertEqual(load(E['A']/'jobs'/j['id']/'STATE.json'),j)
 def test_unchanged_automatic_admission(self):
  from replacement_policy import admission
  c=dict(eligible=21,policy_count=21,threshold=15,recent=21,head_age=1,LIB_age=1,all_running=True,RAM=2*1024**3,swap_free=20*1024**3,disk=30*1024**3,bank_units=999999999,cpu_pressure60=81)
  s=dict(daily_jobs=0,daily_units=0,total_units=0,since_last=99999)
  self.assertEqual(admission(c,s),'WAIT_CPU_HEADROOM')
if __name__=='__main__':unittest.main()
