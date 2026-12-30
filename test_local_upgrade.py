"""Offline coverage for selection, startup fallback, calculator and inference contract."""
import importlib.util
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("upgrade_smem", ROOT/"__init__.py", submodule_search_locations=[str(ROOT)])
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)
from upgrade_smem import local_model_runtime as lm, public_model as pm
from upgrade_smem.hybrid_router import NoModel

class FakeProcess:
    def __init__(self):
        self.stopped=False
    def poll(self): return 0 if self.stopped else None
    def terminate(self): self.stopped=True
    def kill(self): self.stopped=True
    def wait(self, timeout): return 0

class UpgradeTests(unittest.TestCase):
    def test_choose_balanced(self):
        self.assertEqual(lm.profiles("auto", 420_000_000), (lm.BALANCED,lm.LITE))
    def test_low_memory_lite(self):
        self.assertEqual(lm.profiles("auto", 300_000_000), (lm.LITE,))
        self.assertEqual(lm.profiles("auto", None), (lm.LITE,))
        self.assertEqual(lm.profiles("lite", 500_000_000), (lm.LITE,))
    def test_bad_profile(self):
        with self.assertRaises(ValueError):
            lm.profiles("huge", 500_000_000)
    def test_headroom(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            (root/"memory.max").write_text("500000000")
            (root/"memory.current").write_text("100000000")
            self.assertEqual(lm.memory_headroom(root),400_000_000)
            (root/"memory.max").write_text("max")
            self.assertIsNone(lm.memory_headroom(root))
    def test_startup_fallback(self):
        launched=[]
        def spawn(args, **kwargs):
            p=FakeProcess()
            launched.append((args,p))
            return p
        values=iter(range(1000))
        proc, profile=lm.start_model("auto", measure=lambda: 420_000_000,
            check_ready=lambda: len(launched)==2,launch=spawn,
            clock=lambda:next(values),sleep=lambda _:None)
        self.assertEqual(profile,lm.LITE)
        self.assertTrue(launched[0][1].stopped)
        self.assertIs(proc,launched[1][1])
        self.assertFalse(proc.stopped)
        self.assertIn("127.0.0.1",launched[0][0])
        lm.stop_model(proc)
        self.assertTrue(proc.stopped)
    def test_balanced_success(self):
        proc=FakeProcess()
        selected,profile=lm.start_model("auto",measure=lambda:430_000_000,
            check_ready=lambda:True,launch=lambda *a,**k:proc)
        self.assertIs(selected,proc)
        self.assertEqual(profile,lm.BALANCED)
    def test_unsafe_headroom_no_process(self):
        proc,profile=lm.start_model("auto",measure=lambda:100_000_000,
            launch=lambda *a,**k:self.fail("must not start"))
        self.assertIsNone(proc)
        self.assertIsNone(profile)
    def test_calculator(self):
        with patch.object(pm,"_post",side_effect=AssertionError("must not call model")):
            r=pm.create_router(lm.BALANCED)
            for query,answer in [("8 + 4","12"),("12 - 4","8"),("7 × 8","56"),
                 ("0.1 + 0.2","0.3"),("12 ÷ 3","4"),("1/0","Division by zero is undefined.")]:
                result=r.route(query,"",allow_cloud=False)
                self.assertEqual(result["provider"],"local-calculator")
                self.assertEqual(result["reply"],answer)
    def test_inference_contract(self):
        payload={"choices":[{"message":{"content":"Batched test answer."},"finish_reason":"stop"}]}
        with patch.dict("os.environ", {"SMEM_PUBLIC_ALLOW_CLOUD":"false"}),patch.object(pm,"_post",return_value=payload) as post:
            r=pm.create_router(lm.BALANCED)
            result=r.route("Explain photosynthesis.","authorized facts",allow_cloud=False)
            self.assertEqual(result["provider"],"local-smollm2-360m")
            self.assertEqual(result["reply"],"Batched test answer.")
            self.assertEqual(post.call_args.args[0],"http://127.0.0.1:11435/v1/chat/completions")
            self.assertEqual(post.call_args.args[1]["model"],"smollm2-360m")
            self.assertIn("authorized facts",str(post.call_args.args[1]))
            self.assertLessEqual(post.call_args.args[3],22)
    def test_truncation_reported_not_hidden(self):
        payload={"choices":[{"message":{"content":"Incomplete answer"},"finish_reason":"length"}]}
        with patch.object(pm,"_post",return_value=payload):
            response=pm.create_router(lm.LITE).route("Explain a topic","")
            self.assertIn("response length limit",response["reply"])
            self.assertEqual(response["provider"],"local-smollm2-135m")
    def test_no_model_calculator_still_works(self):
        with patch.dict("os.environ",{"SMEM_PUBLIC_ALLOW_CLOUD":"false"}):
            r=pm.create_router(None)
            self.assertEqual(r.route("1+1","")["reply"],"2")
            with self.assertRaises(NoModel):
                r.route("Explain an idea","")
if __name__=="__main__":
    unittest.main()
