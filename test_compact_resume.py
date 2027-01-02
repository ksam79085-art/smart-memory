"""Authenticated MCP continuation regression: compact by default, full opt-in."""
import json
import unittest
import test_public_release as base

class CompactResumeTests(unittest.TestCase):
    setUp, token, rpc, call, ok = (getattr(base.PublicTests,n) for n in
                                ("setUp","token","rpc","call","ok"))

    def test_compact_default_and_full(self):
        ns="compact"
        self.ok("memory_remember",{"ns":ns,"type":"decision","text":"Choose SQLite","details":{"reason":"synthetic test"}})
        task=self.ok("memory_remember",{"ns":ns,"type":"task","text":"Run tests","details":{"progress":20}})
        result=self.ok("project_resume",{"ns":ns})
        self.assertEqual(set(result),{"active_decisions","pending_tasks","pending_conflicts","next_step"})
        self.assertEqual(result["active_decisions"]["count"],1)
        self.assertEqual(result["pending_tasks"]["items"][0]["id"],task["id"])
        self.assertEqual(result["next_step"],"Run tests")
        self.assertLess(len(json.dumps(result,ensure_ascii=False)),800)
        full=self.ok("project_resume",{"ns":ns,"full":True})
        self.assertEqual(full["dashboard"]["namespace"],ns)
        self.assertEqual(full["task_summary"]["total"],1)
        self.assertEqual(full["pending"],self.ok("project_resume",{"ns":ns,"compact":False})["pending"])
        schema=self.rpc("tools/list",token=self.token()).json()["result"]["tools"]
        self.assertEqual(len(schema),26)
        tool=next(t for t in schema if t["name"]=="project_resume")
        self.assertEqual(tool["description"],"One-command project continuation across AIs. Returns active decisions, pending tasks, conflicts, and next step.")

    def test_linked_warning_preserved_in_compact(self):
        ns="linked"
        old=self.ok("memory_remember",{"ns":ns,"text":"City Jaipur","details":{"key":"city"}})
        task=self.ok("memory_remember",{"ns":ns,"type":"task","text":"Book Jaipur ticket","details":{"links":[old["id"]]}})
        new=self.ok("memory_update",{"ns":ns,"id":old["id"],"text":"City Pune"})
        r=self.ok("project_resume",{"ns":ns})
        self.assertIn("Confirm",r["next_step"])
        t=r["pending_tasks"]["items"][0]
        self.assertEqual(t["id"],task["id"]);self.assertTrue(t["clarification_required"])
        self.assertEqual(t["linked_change"]["previous_id"],old["id"])
        self.assertEqual(t["linked_change"]["current_id"],new["id"])
        self.assertLess(len(json.dumps(r,ensure_ascii=False)),800)

    def test_conflict_resolution_and_no_silent_drop(self):
        ns="conflict-compact"
        old=self.ok("memory_remember",{"ns":ns,"type":"decision","text":"Budget 100","details":{"key":"budget","reason":"test"}})
        reject=self.ok("memory_remember",{"ns":ns,"type":"decision","text":"Budget 200","details":{"key":"budget","reason":"new proposal"}})
        self.assertEqual(reject["result"],"conflict")
        self.assertFalse(reject["written"])
        r=self.ok("project_resume",{"ns":ns})
        self.assertEqual(r["pending_conflicts"]["count"],1)
        self.assertIn("Confirm",r["next_step"]);self.assertLess(len(json.dumps(r,ensure_ascii=False)),800)
        c=r["pending_conflicts"]["items"][0]
        full=self.ok("project_resume",{"ns":ns,"full":True})
        self.assertEqual(full["review"]["count"],1)
        self.assertEqual(self.ok("project_resume",{"ns":ns},self.token("bob"))["pending_conflicts"]["count"],0)
        self.ok("memory_update",{"ns":ns,"id":old["id"],"conflict_id":c["id"],"conflict_resolution":"keep"})
        self.assertEqual(self.ok("project_resume",{"ns":ns})["pending_conflicts"]["count"],0)
        self.assertEqual(self.ok("memory_list",{"ns":ns})["memories"][0]["id"],old["id"])

    def test_truncation_not_silent(self):
        ns="long"
        for i in range(12):
            self.ok("memory_remember",{"ns":ns,"type":"task","text":f"Task {i} "+"x"*500})
        r=self.ok("project_resume",{"ns":ns})
        self.assertEqual(r["pending_tasks"]["count"],12)
        self.assertTrue(r["pending_tasks"]["truncated"])
        self.assertLess(len(json.dumps(r,ensure_ascii=False)),800)
        self.assertIsNotNone(r["next_step"])
