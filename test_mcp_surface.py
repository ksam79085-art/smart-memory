"""End-to-end MCP surface smoke test using disposable storage and signed test tokens.

The model-free case verifies an explicit failure, not model inference. The
opt-in real-model test in test_local_upgrade verifies generation separately.
"""
import json
import unittest

import test_public_release as base


class MCPSurfaceSmoke(unittest.TestCase):
    setUp, token, rpc, call, ok = (
        getattr(base.PublicTests, name) for name in ("setUp", "token", "rpc", "call", "ok")
    )

    def test_all_tools_with_disposable_account(self):
        # Use independent synthetic identities at the default production cap.
        # for the workflow helper calls; this models independent authorized users.
        ns = "smoke"
        seen = set()
        owner = self.token(sub="smoke-owner")
        helper = self.token(sub="smoke-helper")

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

        # Read-only utility and synthetic import tests with an independent user.
        self.assertEqual(run_helper("memory_list",{"ns":ns})["total"],0)
        raw=json.dumps([{"role":"user","content":"Synthetic test note"}])
        p=run_helper("chat_preview",{"raw":raw})
        self.assertFalse(p["stored"])
        self.assertEqual(len(run_helper("chat_import",{"ns":ns,"raw":raw,"selected":[0],"source":"smoke","approved":True,"preview_id":p["preview_id"]})["records"]),1)
        self.assertTrue(run_helper("preference_feedback",{"ns":ns,"topic":"format","preference":"Short","approved":True})["written"])
        self.assertEqual(run_helper("project_resume",{"ns":ns})["dashboard"]["namespace"],ns)
        self.assertEqual(run_helper("project_run",{"ns":ns,"steps":["profile","resume","review"]})["completed"],["profile","resume","review"])
        self.assertEqual(run_helper("answer_review",{"body":"8+4=12"})["error_count"],0)
        self.assertIn("Goal",run_helper("prompt_review",{"goal":"Smoke test"})["draft"])
        self.assertIn("[EMAIL]",run_helper("privacy_scan",{"body":"audit@example.org"})["redacted"])
        self.assertEqual(run_helper("what_if",{"scenarios":[{"name":"test","units":100,"value_per_unit":500,"cost_per_unit":300,"overhead":5000}]})["scenarios"][0]["net"],"15000.00")
        self.assertEqual(run_helper("undo_preview",{"target":"test","before":"A","after":"B","current":"B"})["replacement"],"A")
        self.assertTrue(run_helper("proof_of_work",{"items":[{"requirement":"test","expected":"OK","observed":"OK","artifact":"synthetic"}]})["all_matched"])

        # Third independent subject, still respecting the default per-subject budget.
        utility=self.token(sub="smoke-utilities")
        rows=run("compare_answers",{"options":[{"name":"A","answer":"one","input_per_million":0,"output_per_million":0},{"name":"B","answer":"two","input_per_million":0,"output_per_million":0}],"required":["two"],"input_tokens":10,"output_tokens":10},utility)
        self.assertEqual(rows["lowest_known_cost_meeting_phrases"],"B")
        self.assertTrue(run("document_check",{"fields":[{"document":"a","location":"p1","key":"x","value":"1"},{"document":"b","location":"p1","key":"x","value":"2"}]},utility)["issues"][0]["differs"])
        self.assertEqual(run("review_evidence",{"items":[{"claim":"test","source":"fixture","excerpt":"test","relation":"supports"}]},utility)["claims"][0]["assessment"],"supported_by_supplied_evidence")
        result=self.call("brain_query",{"message":"Calculate 8+4"},utility)
        self.assertTrue(result["isError"],result)
        self.assertIn("Local model is not configured",result["content"][0]["text"])
        seen.add("brain_query")
        self.assertGreaterEqual(run("performance_report",{},utility)["sample"],4)
        tools=self.rpc("tools/list",token=utility).json()["result"]["tools"]
        self.assertEqual(seen,{row["name"] for row in tools})
        self.assertEqual(len(seen),27)
