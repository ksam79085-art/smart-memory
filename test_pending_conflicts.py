"""Durable conflict proposals via actual authenticated MCP calls in disposable store."""
import unittest
from unittest.mock import patch
import test_public_release as base
from public_smem.intelligence import Book

class PendingConflictTests(unittest.TestCase):
    setUp, token, rpc, call, ok = (getattr(base.PublicTests,name) for name in ("setUp","token","rpc","call","ok"))
    # Use the actual test fixture and authenticated MCP calls, never live data.
    def test_queue_dedup_isolation_encryption_and_review(self):
        ns="conflict-test"
        first=self.ok("memory_remember",{"ns":ns,"text":"Original city is Jaipur","details":{"key":"synthetic.city","source":"fixture","aliases":["hometown"]}})
        body={"ns":ns,"text":"Private candidate city is Pune","details":{"key":"synthetic.city"}}
        second=self.ok("memory_remember",body)
        self.assertEqual(second["result"],"conflict")
        self.assertFalse(second["written"])
        self.assertTrue(second["conflict_queued"])
        self.assertTrue(second["queue_written"])
        repeat=self.ok("memory_remember",body)
        self.assertEqual(repeat["conflict_id"],second["conflict_id"])
        self.assertFalse(repeat["queue_written"])
        self.assertEqual(self.ok("memory_list",{"ns":ns})["total"],1)
        self.assertEqual(self.ok("memory_list",{"ns":ns})["memories"][0]["id"],first["id"])
        resume=self.ok("project_resume",{"ns":ns,"full":True})
        self.assertEqual(resume["review"]["count"],1)
        self.assertEqual(resume["pending_conflicts"]["items"][0]["conflicting_text"],body["text"])
        self.assertEqual(resume["pending_conflicts"]["items"][0]["existing_id"],first["id"])
        self.assertIsNotNone(resume["next_step"])
        self.assertEqual(self.ok("project_run",{"ns":ns,"steps":["review"]})["results"]["review"]["pending_conflicts"]["count"],1)
        self.assertEqual(self.ok("project_resume",{"ns":ns,"full":True},self.token(sub="bob"))["pending_conflicts"]["count"],0)
        self.assertEqual(self.ok("project_resume",{"ns":"other","full":True})["pending_conflicts"]["count"],0)
        readonly=self.token(scope="memory:read")
        denied=self.call("memory_remember",dict(body,text="unauthorized"),readonly)
        self.assertTrue(denied.get("isError"))
        self.assertEqual(self.ok("project_resume",{"ns":ns,"full":True})["pending_conflicts"]["count"],1)
        with self.store.open("alice",read_only=True) as m:
            row=m._conn.execute("select payload from pending_conflicts").fetchone()
            self.assertTrue(row["payload"].startswith("f1:"))
            self.assertNotIn(body["text"],row["payload"])
            self.assertIn(body["text"],m.crypto.decrypt(row["payload"]))

    def test_keep_and_replace_explicitly_preserve_history(self):
        ns="resolve-test"
        first=self.ok("memory_remember",{"ns":ns,"text":"City Jaipur","details":{"key":"synthetic.city","source":"fixture","aliases":["hometown"]}})
        args=lambda text:{"ns":ns,"text":text,"details":{"key":"synthetic.city"}}
        rejected=self.ok("memory_remember",args("City rejected"))
        accepted=self.ok("memory_remember",args("City accepted"))
        # Existing public memory_update parameters will be wired by parent.
        with self.store.open("alice") as m, m._conn:
            kept=Book(m,ns).resolve_conflict(first["id"],rejected["conflict_id"],"keep")
            self.assertTrue(kept["conflict_resolved"])
            self.assertFalse(kept["written"])
        self.assertEqual(self.ok("memory_history",{"ns":ns,"id":first["id"]})["total"],1)
        self.assertEqual(self.ok("project_resume",{"ns":ns,"full":True})["pending_conflicts"]["count"],1)
        with self.store.open("alice") as m, m._conn:
            changed=Book(m,ns).resolve_conflict(first["id"],accepted["conflict_id"],"replace")
            self.assertTrue(changed["written"])
            self.assertTrue(changed["conflict_resolved"])
        final=self.ok("memory_list",{"ns":ns})["memories"][0]
        self.assertEqual(final["text"],"City accepted")
        self.assertEqual(final["aliases"],["hometown"])
        self.assertEqual(final["original_source"],"fixture")
        self.assertEqual(final["version"],2)
        self.assertEqual(self.ok("memory_history",{"ns":ns,"id":first["id"]})["total"],2)
        self.assertEqual(self.ok("project_resume",{"ns":ns,"full":True})["pending_conflicts"]["count"],0)

    def test_stale_and_delete_queue(self):
        ns="stale-test"
        a=self.ok("memory_remember",{"ns":ns,"text":"City one","details":{"key":"city"}})
        c=self.ok("memory_remember",{"ns":ns,"text":"City candidate","details":{"key":"city"}})
        b=self.ok("memory_update",{"ns":ns,"id":a["id"],"text":"City two"})
        current=self.ok("project_resume",{"ns":ns,"full":True})["pending_conflicts"]["items"][0]
        self.assertTrue(current["stale_target"])
        self.assertEqual(current["current_id"],b["id"])
        self.assertEqual(current["current_version"],2)
        with self.store.open("alice") as m, m._conn:
            with self.assertRaisesRegex(ValueError,"Conflict target changed"):
                Book(m,ns).resolve_conflict(a["id"],c["conflict_id"],"replace")
        preview=self.ok("memory_delete",{"ns":ns,"id":b["id"],"preview":True})
        self.assertEqual(preview["pending_conflicts_affected"],1)
        dropped=self.ok("memory_delete",{"ns":ns,"id":b["id"],"expected_current_id":b["id"]})
        self.assertEqual(dropped["pending_conflicts_removed"],1)
        self.assertEqual(self.ok("project_resume",{"ns":ns,"full":True})["pending_conflicts"]["count"],0)
        self.assertEqual(self.ok("memory_history",{"ns":ns,"id":b["id"]})["total"],0)
        with self.store.open("alice",read_only=True) as m:
            self.assertEqual(m._conn.execute("select count(*) from pending_conflicts").fetchone()[0],0)

    def test_queue_keeps_linked_staleness_and_no_orphan_links(self):
        ns="links-test"
        city=self.ok("memory_remember",{"ns":ns,"text":"City: Jaipur","details":{"key":"city"}})
        task=self.ok("memory_remember",{"ns":ns,"text":"Travel to Jaipur","type":"task","details":{"links":[city["id"]]}})
        changed=self.ok("memory_update",{"ns":ns,"id":city["id"],"text":"City: Pune"})
        other=self.ok("memory_remember",{"ns":ns,"text":"Decision blue","type":"decision","details":{"key":"choice","reason":"test"}})
        queued=self.ok("memory_remember",{"ns":ns,"text":"Decision linking city","type":"decision","details":{"key":"choice","reason":"test","links":[changed["id"]]}})
        resume=self.ok("project_resume",{"ns":ns,"full":True})
        self.assertEqual(resume["linked_context_review"]["count"],1)
        self.assertIsNone(resume["task_summary"]["ready_id"])
        self.assertEqual(resume["pending_conflicts"]["count"],1)
        self.assertIn("Confirm",resume["next_step"])
        delete=self.ok("memory_delete",{"ns":ns,"id":changed["id"],"preview":True})
        self.assertEqual(delete["pending_conflicts_affected"],1)
        self.ok("memory_delete",{"ns":ns,"id":changed["id"],"expected_current_id":changed["id"]})
        self.assertEqual(self.ok("project_resume",{"ns":ns,"full":True})["pending_conflicts"]["count"],0)
        self.assertEqual(self.ok("memory_list",{"ns":ns})["total"],2)

    def test_capacity_and_blocked_next_step(self):
        ns="bounded"
        self.assertEqual(self.ok("project_resume",{"ns":ns,"full":True})["pending_conflicts"]["count"],0)
        self.ok("memory_remember",{"ns":ns,"type":"task","text":"Blocked test","details":{"state":"blocked"}})
        self.assertIsNotNone(self.ok("project_resume",{"ns":ns,"full":True})["next_step"])
        first=self.ok("memory_remember",{"ns":ns,"text":"Original","details":{"key":"k"}})
        with patch("public_smem.intelligence.CONFLICT_NAMESPACE_LIMIT",2):
            a=self.ok("memory_remember",{"ns":ns,"text":"Candidate A","details":{"key":"k"}})
            b=self.ok("memory_remember",{"ns":ns,"text":"Candidate B","details":{"key":"k"}})
            c=self.ok("memory_remember",{"ns":ns,"text":"Candidate C","details":{"key":"k"}})
            repeat=self.ok("memory_remember",{"ns":ns,"text":"Candidate A","details":{"key":"k"}})
        self.assertTrue(a["conflict_queued"])
        self.assertTrue(b["conflict_queued"])
        self.assertFalse(c["conflict_queued"])
        self.assertFalse(c["written"])
        self.assertEqual(a["conflict_id"],repeat["conflict_id"])
        self.assertEqual(self.ok("project_resume",{"ns":ns,"full":True})["pending_conflicts"]["count"],2)

if __name__=="__main__":
    unittest.main()
