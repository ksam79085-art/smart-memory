"""Exercise all 26 memory tools with one authenticated disposable subject.

The concurrent case repeats the same operation sequence for independent
subjects, with stock rate/queue settings and no external AI provider calls.
"""
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import test_public_release as base
from public_smem import SmartMemoryEngine


class MCPSurfaceSmoke(unittest.TestCase):
    setUp, token, rpc, call, ok = (
        getattr(base.PublicTests, name) for name in ("setUp", "token", "rpc", "call", "ok")
    )

    def exercise(self,subject):
        ns = "smoke"
        seen = set()
        owner = self.token(sub=subject)
        helper = owner

        def run(name, args=None, token=owner):
            result = self.ok(name, args or {}, token)
            seen.add(name)
            return result

        def run_helper(name, args=None):
            return run(name, args, helper)

        first = run("memory_remember", {"ns":ns,"text":"Color: Blue","details":{"key":"demo.color"}})["id"]
        self.assertEqual(run("memory_search",{"ns":ns,"query":"Blue"})["memories"][0]["id"],first)
        self.assertEqual(run("memory_list",{"ns":ns})["total"],1)
        self.assertEqual(run("memory_check",{"ns":ns,"key":"demo.color","claim":"Color: Blue"})["verdict"],"matches_saved")
        second = run("memory_update",{"ns":ns,"id":first,"text":"Color: Green"})["id"]
        self.assertEqual(len(run("memory_history",{"ns":ns,"id":second})["history"]),2)
        self.assertEqual(run("memory_graph",{"ns":ns,"id":second})["nodes"][0]["id"],second)
        self.assertFalse(run("memory_handoff",{"ns":ns,"ids":[second],"redacted":True})["sent"])
        third = run("memory_restore",{"ns":ns,"id":second,"previous_id":first})["id"]
        fourth = run("undo_change",{"ns":ns,"id":third})["id"]
        preview=run("memory_delete",{"ns":ns,"id":fourth,"preview":True})
        self.assertTrue(run("memory_delete",{"ns":ns,"id":fourth,"expected_current_id":preview["current_id"]})["deleted"])

        # Continue using the same subject, not a rotated account.
        self.assertEqual(run_helper("memory_list",{"ns":ns})["total"],0)
        raw=json.dumps([{"role":"user","content":"Synthetic test note "+subject}])
        p=run_helper("chat_preview",{"raw":raw})
        self.assertFalse(p["stored"])
        self.assertEqual(len(run_helper("chat_import",{"ns":ns,"raw":raw,"selected":[0],"source":"smoke","approved":True,"preview_id":p["preview_id"]})["records"]),1)
        self.assertTrue(run_helper("preference_feedback",{"ns":ns,"topic":"format","preference":"Short","approved":True})["written"])
        self.assertEqual(run_helper("project_resume",{"ns":ns,"full":True})["dashboard"]["namespace"],ns)
        self.assertEqual(run_helper("project_run",{"ns":ns,"steps":["profile","resume","review"]})["completed"],["profile","resume","review"])
        self.assertEqual(run_helper("answer_review",{"body":"8+4=12"})["error_count"],0)
        self.assertIn("Goal",run_helper("prompt_review",{"goal":"Smoke test"})["draft"])
        self.assertIn("[EMAIL]",run_helper("privacy_scan",{"body":"audit@example.org"})["redacted"])
        self.assertEqual(run_helper("what_if",{"scenarios":[{"name":"test","units":100,"value_per_unit":500,"cost_per_unit":300,"overhead":5000}]})["scenarios"][0]["net"],"15000.00")
        self.assertEqual(run_helper("undo_preview",{"target":"test","before":"A","after":"B","current":"B"})["replacement"],"A")
        self.assertTrue(run_helper("proof_of_work",{"items":[{"requirement":"test","expected":"OK","observed":"OK","artifact":"synthetic"}]})["all_matched"])

        utility=owner
        rows=run("compare_answers",{"options":[{"name":"A","answer":"one","input_per_million":0,"output_per_million":0},{"name":"B","answer":"two","input_per_million":0,"output_per_million":0}],"required":["two"],"input_tokens":10,"output_tokens":10},utility)
        self.assertEqual(rows["lowest_known_cost_meeting_phrases"],"B")
        self.assertTrue(run("document_check",{"fields":[{"document":"a","location":"p1","key":"x","value":"1"},{"document":"b","location":"p1","key":"x","value":"2"}]},utility)["issues"][0]["differs"])
        self.assertEqual(run("review_evidence",{"items":[{"claim":"test","source":"fixture","excerpt":"test","relation":"supports"}]},utility)["claims"][0]["assessment"],"supported_by_supplied_evidence")
        self.assertGreaterEqual(run("performance_report",{},utility)["sample"],26)
        tools=self.rpc("tools/list",token=utility).json()["result"]["tools"]
        self.assertEqual(seen,{row["name"] for row in tools})
        self.assertEqual(len(seen),26)
        records=run("memory_list",{"ns":ns})["memories"]
        self.assertTrue(any(subject in record["text"] for record in records))
        return seen

    def test_all_26_consecutive_same_subject(self):
        with patch.dict(os.environ,{"GEMINI_EMBED_MODEL":"must-not-use","SMEM_PROVIDER":"gemini","GEMINI_API_KEY":"synthetic-not-real","SMEM_PUBLIC_ALLOW_CLOUD":"true"}), \
             patch.object(SmartMemoryEngine,"_http_post_json",side_effect=AssertionError("External AI called")):
            self.assertEqual(len(self.exercise("audit-one")),26)

    def test_all_26_concurrent_independent_subjects(self):
        with patch.object(SmartMemoryEngine,"_http_post_json",side_effect=AssertionError("External AI called")):
            subjects=("audit-alice","audit-bob","audit-carol")
            with ThreadPoolExecutor(max_workers=3) as pool:
                results=list(pool.map(self.exercise,subjects))
            self.assertTrue(all(len(result)==26 for result in results))
            for subject in subjects:
                records=self.ok("memory_list",{"ns":"smoke"},self.token(sub=subject))["memories"]
                all_text=" ".join(record["text"] for record in records)
                self.assertIn(subject,all_text)
                for other in subjects:
                    if other!=subject:
                        self.assertNotIn(other,all_text)
