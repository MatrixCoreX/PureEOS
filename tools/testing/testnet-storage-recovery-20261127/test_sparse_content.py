"""Prove sparse allocation does not change the content proof."""
from pathlib import Path
import ast,errno,hashlib,os,tempfile,unittest
source=Path(__file__).with_name('cold_migrate_worker_r2.py')
fn=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.FunctionDef)and n.name=='content_digest')
namespace=dict(hashlib=hashlib,os=os,errno=errno)
exec(compile(ast.Module(body=[fn],type_ignores=[]),str(source),'exec'),namespace)
digest=namespace['content_digest']
class SparseContent(unittest.TestCase):
 def test_zero_allocation_content_offset_and_length(self):
  with tempfile.TemporaryDirectory()as t:
   a=Path(t)/'a';b=Path(t)/'b';length=96*1024**2
   for path in [a,b]:
    with path.open('wb')as f:f.truncate(length);f.seek(8*1024**2+17);f.write(b'example');f.seek(64*1024**2+23);f.write(b'last')
   with b.open('r+b')as f:f.seek(20*1024**2);f.write(b'\0'*(2*1024**2))
   proof=digest(a);self.assertEqual(proof,digest(b))
   with b.open('r+b')as f:f.seek(64*1024**2+23);f.write(b'lost')
   self.assertNotEqual(proof,digest(b))
   with b.open('r+b')as f:f.seek(64*1024**2+23);f.write(b'last');f.truncate(length+1)
   self.assertNotEqual(proof,digest(b))
 def test_all_holes_and_allocated_zeros(self):
  with tempfile.TemporaryDirectory()as t:
   a=Path(t)/'a';b=Path(t)/'b';length=96*1024**2
   with a.open('wb')as f:f.truncate(length)
   with b.open('wb')as f:f.truncate(length);f.write(b'\0'*(1024**2))
   self.assertEqual(digest(a),digest(b))
if __name__=='__main__':unittest.main()
