"""Verify the existing suite exercises every advertised memory tool."""
from collections import Counter
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
import test_public_release as base
original=base.PublicTests.ok
calls=Counter()
def tracked(self,name,*args,**kwargs):
    result=original(self,name,*args,**kwargs)
    calls[name]+=1
    return result
base.PublicTests.ok=tracked
run=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.discover(str(ROOT),pattern="test*.py"))
print(dict(sorted(calls.items())))
print("Successful MCP calls verified:",sum(calls.values()),"distinct tools:",len(calls))
sys.exit(0 if run.wasSuccessful() and len(calls)==26 else 1)
