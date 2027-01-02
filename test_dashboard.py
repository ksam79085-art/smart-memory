"""Isolated tests for existing tools. No real user data or external calls."""
import json
import unittest
from unittest.mock import patch
import test_public_release as base
from public_smem import review


class DashboardTests(unittest.TestCase):
    setUp, token, rpc, call, ok = (getattr(base.PublicTests, n)
        for n in ("setUp", "token", "rpc", "call", "ok"))

    def save(self,text,kind="fact",ns="demo",**details):
        return self.ok("memory_remember",dict(text=text,type=kind,ns=ns,details=details))

    def test_temporary_read_is_in_memory(self):
        with self.store.open("fresh-reader",read_only=True) as m:
            self.assertEqual(m._conn.execute("PRAGMA database_list").fetchone()[2],"")
            self.assertEqual(m._conn.execute("PRAGMA query_only").fetchone()[0],1)

    def test_widget(self):
        token=self.token()
        tools=self.rpc("tools/list",token=token).json()["result"]["tools"]
        self.assertEqual(len(tools),26)
        self.assertNotIn("brain_query", {t["name"] for t in tools})
        tool=next(t for t in tools if t["name"]=="project_resume")
        uri=tool["_meta"]["ui"]["resourceUri"]
        self.assertEqual(self.rpc("resources/read",dict(uri=uri)).status_code,401)
        page=self.rpc("resources/read",dict(uri=uri),token).json()["result"]["contents"][0]
        self.assertEqual(page["mimeType"],"text/html;profile=mcp-app")
        self.assertNotIn("innerHTML",page["text"])
        self.assertIn("ui/notifications/tool-result",page["text"])
        self.assertFalse(page["_meta"]["ui"]["csp"]["connectDomains"])

    def test_redaction(self):
        for text in ("Name: Riya Sharma, demo@example.org\nKal Riya Sharma se meeting hai.",
                     "Kal Riya Sharma se meeting hai.","नाम: सीमा शर्मा\nकल सीमा शर्मा से मिलना है"):
            response=self.ok("privacy_scan",dict(body=text))
            self.assertNotIn("Sharma",str(response))
            self.assertNotIn("शर्मा",str(response))
        self.assertEqual(self.ok("privacy_scan",dict(body="Project name: Northstar"))["redaction_count"],0)
        self.assertIn("Riya Sharma",review.redact("Riya Sharma")["redacted"])

    def test_transfer(self):
        first=self.save("Name: Riya Sharma")["id"]
        second=self.save("Meeting with Riya Sharma",kind="task",progress=30,next_step="Email demo@example.org")["id"]
        packet=self.ok("memory_handoff",dict(ns="demo",ids=[second,first]))
        self.assertFalse(packet["sent"])
        self.assertNotIn("Riya",str(packet))
        self.assertNotIn("demo@",str(packet))
        self.assertTrue(packet["fits_chat_preview"])
        raw=packet["portable_json"]
        self.assertNotIn(second,raw)
        self.assertEqual(json.loads(json.loads(raw)["messages"][0]["content"])["progress"],30)
        scan=self.ok("chat_preview",dict(raw=raw))
        self.assertEqual(scan["selectable"],[0,1])
        args=dict(raw=raw,selected=[0],preview_id=scan["preview_id"],source="export",ns="other")
        self.assertTrue(self.call("chat_import",dict(args,approved=False))["isError"])
        self.assertEqual(self.ok("chat_import",dict(args,approved=True))["added"],1)
        self.assertEqual(self.ok("memory_list",dict(ns="other"))["memories"][0]["type"],"document")

    def test_timeline(self):
        with patch("public_smem.intelligence.time.time_ns",return_value=100000000000):
            i=self.save("Blue")["id"]
        j=self.ok("memory_update",dict(id=i,ns="demo",text="Green"))["id"]
        self.ok("memory_restore",dict(id=j,previous_id=i,ns="demo"))
        self.save("Elsewhere",ns="different")
        page=self.ok("memory_history",dict(ns="demo",limit=1))
        self.assertEqual(page["history"][0]["event"],"restored")
        self.assertEqual(page["total"],3)
        self.assertEqual(page["next_offset"],1)
        old=self.ok("memory_history",dict(ns="demo",since=100,until=101))
        self.assertEqual([r["id"] for r in old["history"]],[i])
        self.assertEqual(self.ok("memory_history",dict(ns="demo"),self.token("bob"))["total"],0)
        self.save("New")
        self.assertTrue(self.call("memory_history",dict(ns="demo",offset=1,expected_snapshot=page["snapshot"]))["isError"])

    def test_contradiction(self):
        i=self.save("Budget is ₹50,000")["id"]
        self.assertNotIn("possible_conflicts",self.save("Budget: ₹50000"))
        row=self.save("Budget: ₹55000",kind="assumption")
        self.assertTrue(row["review_required"])
        self.assertTrue(row["possible_conflicts"][0]["unconfirmed"])
        check=self.ok("project_run",dict(ns="demo",steps=["review"]))
        self.assertTrue(check["results"]["review"]["possible_conflicts"]["count"])
        self.assertIn(i,str(self.ok("memory_list",dict(ns="demo"))))
        self.assertNotIn("possible_conflicts",self.save("Budget: ₹75000",ns="separate"))

    def test_alias_and_polarity(self):
        self.save("Green",key="color")
        self.assertTrue(self.save("Blue",key="colour")["review_required"])
        self.save("We use cloud")
        self.assertTrue(self.save("We do not use cloud")["review_required"])
        self.assertNotIn("possible_conflicts", self.save("Budget is unknown",kind="document"))

    def test_resume(self):
        self.save("Blocked",kind="task",state="blocked",progress=10,due=1)
        self.save("Complete",kind="task",state="done")
        i=self.save("Build",kind="goal",progress=40,next_step="Run tests")["id"]
        with patch("public_smem.intelligence.now",return_value=10):
            self.save("Expired secret",expires=20)
        r=self.ok("project_resume",dict(ns="demo",full=True))
        self.assertEqual(r["dashboard"]["focus"]["id"],i)
        self.assertEqual(r["next_step"],"Run tests")
        self.assertEqual(r["dashboard"]["average_task_progress"],50)
        self.assertEqual(r["task_summary"]["blocked"],1)
        self.assertNotIn("Expired secret",str(r))
        self.assertEqual(r["dashboard"]["expired"],1)
        self.assertIsNone(self.ok("project_resume",dict(ns="demo",full=True),self.token("bob"))["dashboard"]["focus"])

    def test_no_silent_old_values(self):
        i=self.save("Old text")["id"]
        j=self.ok("memory_update",dict(id=i,ns="demo",text="Replacement"))["id"]
        data=self.ok("project_resume",dict(ns="demo",full=True))
        self.assertNotIn("Old text",str(data))
        self.assertEqual(data["dashboard"]["recent"][0]["event"],"updated")
        self.assertEqual(data["dashboard"]["recent"][0]["id"],j)
        self.assertTrue(self.call("memory_handoff",dict(ns="demo",ids=[i]))["isError"])
        self.assertTrue(self.call("memory_handoff",dict(ns="vault_demo",ids=[j]))["isError"])
