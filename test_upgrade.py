"""Run over authenticated MCP HTTP with generated test identities and temporary storage."""
import time
import unittest
from unittest.mock import patch

import test_public_release as base
from public_smem import review


class Upgrade(unittest.TestCase):
    setUp, token, rpc, call, ok = (getattr(base.PublicTests, n)
        for n in ("setUp", "token", "rpc", "call", "ok"))

    def save(self, text, kind="fact", **details):
        return self.ok("memory_remember", dict(text=text, type=kind, details=details))["id"]

    def test_language_search(self):
        self.save("Blue", key="favorite.color", aliases=["ocean"])
        self.save("Blue", kind="project")
        for term, method in [("रंग", "synonym"), ("neela", "synonym"), ("ocean", "exact")]:
            query = dict(query=term, kind="fact")
            result = self.ok("memory_search", query)
            self.assertEqual(result["total_matches"], 1)
            self.assertIn(method, result["memories"][0]["match_methods"])
        self.assertEqual(self.ok("memory_search", dict(query="अनजान"))["total_matches"], 0)

    def test_revisions(self):
        first = self.save("Blue", key="colour", aliases=["sky", "sky"])
        conflict = self.ok("memory_remember", dict(text="Red", details=dict(key="colour")))
        self.assertIn("text", conflict["different_fields"])
        self.assertFalse(conflict["written"])
        same = self.ok("memory_update", dict(id=first, text=" Blue "))
        self.assertEqual((same["result"], same["id"]), ("unchanged", first))
        second = self.ok("memory_update", dict(id=first, text="Green"))
        self.assertIn("text", second["changed_fields"])
        evidence = self.ok("memory_check", dict(key="colour", claim="Blue"))
        self.assertTrue(evidence["matches_older_version"])
        self.assertEqual(evidence["verdict"], "differs")
        args = dict(id=second["id"], previous_id=first)
        preview = self.ok("memory_restore", dict(args, preview=True))
        self.assertFalse(preview["written"])
        self.assertEqual(preview["next_version"], 3)
        third = self.ok("memory_restore", args)
        self.assertEqual(third["restored_from"], first)
        versions = self.ok("memory_history", dict(id=first))["history"]
        self.assertEqual([v["version"] for v in versions], [3, 2, 1])
        self.assertEqual(versions[0]["changed_fields"], third["changed_fields"])
        self.assertEqual(versions[0]["aliases"], ["sky"])

    def test_snapshot(self):
        self.save("Hello")
        page = self.ok("memory_list")
        args = dict(expected_snapshot=page["snapshot"], offset=20)
        self.assertEqual(self.ok("memory_list", args)["memories"], [])
        self.save("World")
        self.assertTrue(self.call("memory_list", args)["isError"])

    def test_graph_and_delete(self):
        i = self.save("One")
        j = self.save("Two", links=[i])
        k = self.save("Three", links=[j])
        self.assertEqual(len(self.ok("memory_graph", dict(id=i))["nodes"]), 2)
        nodes = self.ok("memory_graph", dict(id=i, depth=3))["nodes"]
        self.assertEqual({v["id"]:v["distance"] for v in nodes}, {i:0,j:1,k:2})
        impact = self.ok("memory_delete", dict(id=j, preview=True))
        self.assertEqual(impact["linked_versions_affected"], 1)
        new = self.ok("memory_update", dict(id=j, text="Updated"))["id"]
        self.assertTrue(self.call("memory_delete", dict(id=j, expected_current_id=j))["isError"])
        deleted = self.ok("memory_delete", dict(id=j, expected_current_id=new))
        self.assertEqual(deleted["links_cleaned_in_versions"], 1)
        self.assertEqual(deleted["versions_removed"], 2)
        self.assertEqual(self.ok("memory_graph", dict(id=k))["edges"], [])

    def test_handoff_preview(self):
        i = self.save("Name: Demo User", reason="test@example.org")
        j = self.save("Ready")
        packet = self.ok("memory_handoff", dict(ns="default", ids=[j,i,j], redacted=True))
        self.assertFalse(packet["sent"])
        self.assertEqual([r["id"] for r in packet["records"]], [j,i])
        self.assertNotIn("Demo User", str(packet))
        self.assertNotIn("test@example.org", str(packet))
        self.assertIn("Demo User", str(self.ok("memory_history", dict(id=i))))

    def test_reopen_completed(self):
        mid = self.save("Run checks", "task", state="done")
        self.ok("memory_update", dict(id=mid, details=dict(state="open")))
        task = self.ok("project_resume", dict(ns="default",full=True))["pending"][0]
        self.assertEqual((task["state"], task["progress"]), ("open", 0))

    def test_project_focus(self):
        stalled = self.save("Wait", "task", state="blocked", due=100)
        self.assertEqual(self.ok("project_resume", dict(ns="default",full=True))["next_step"],"Review blocked task: Wait")
        ready = self.save("Check results", "task", due=int(time.time())+3*86400)
        args = dict(ns="default", steps=["alerts","review","resume"], horizon_days=1)
        items = self.ok("project_run", args)["results"]
        self.assertEqual(items["resume"]["next_step"], "Check results")
        self.assertEqual(items["resume"]["task_summary"]["ready_id"], ready)
        self.assertEqual(items["review"]["blocked_without_next_step"], [stalled])
        self.assertEqual(items["alerts"]["by_flag"], {"blocked":1, "overdue":1})
        later = self.ok("project_run", dict(args, horizon_days=4))["results"]
        self.assertEqual(later["alerts"]["by_flag"]["due_soon"], 1)

    def test_preferences_and_undo(self):
        stamp = int(time.time()) + 1000
        args = dict(ns="default", topic="tone", preference="Brief", approved=True, expires=stamp)
        a = self.ok("preference_feedback", args)
        b = self.ok("preference_feedback", dict(args, preference="Detailed", previous=a["id"]))
        changes = dict(ns="default", id=b["id"])
        plan = self.ok("undo_change", dict(changes, preview=True))
        self.assertFalse(plan["written"])
        self.assertEqual(plan["previous_id"], a["id"])
        self.assertEqual(self.ok("undo_change", changes)["restored_from"], a["id"])
        args = dict(ns="default", steps=["profile"])
        result = self.ok("project_run", args)["results"]["profile"][0]
        self.assertEqual((result["version"],result["preference"]), (3,"Brief"))
        with patch("public_smem.intelligence.now", return_value=stamp+1):
            self.assertEqual(self.ok("project_run", args)["results"]["profile"], [])

    def test_external_undo_preview(self):
        args = dict(target="Report", before="Hello", after="Hi", current="Hello")
        self.assertEqual(self.ok("undo_preview", args)["status"], "already_restored")
        preview = self.ok("undo_preview", dict(args, current="Hi"))
        self.assertEqual(preview["length_change"], 3)
        self.assertFalse(preview["executed"])

    def test_project_label_is_not_a_name(self):
        label = "Project name: Northstar"
        self.assertEqual(self.ok("privacy_scan", dict(body=label))["redacted"], label)

    def test_previous_privacy_failure(self):
        sample = "Name: Demo User, demo@example.org and 9876543210"
        scan = self.ok("privacy_scan", dict(body=sample))
        self.assertEqual(scan["detected"], dict(name=1, email=1, number=1))
        self.assertTrue(scan["review_required"])
        self.assertNotIn("Demo User", str(scan))
        self.assertNotIn("9876543210", str(scan))
        self.assertNotIn("demo@example", str(scan))

    def test_multilingual_privacy(self):
        for label in ["नाम: सीमा शर्मा", "मेरा नाम रवि है", "Mera naam Demo User",
                      "My name is Alice Example", '"name": "Example Person"']:
            result = self.ok("privacy_scan", dict(body=label))
            self.assertIn("[NAME]", result["redacted"])
            self.assertEqual(result["redaction_count"], 1)
        body = "address: 20 Example Avenue\nABCDE1234F"
        self.assertEqual(self.ok("privacy_scan", dict(body=body))["detected"], {"pan":1,"address":1})

    def test_import_review(self):
        raw = "Name: Demo User\nSecond line\nSecond line"
        preview = self.ok("chat_preview", dict(raw=raw))
        self.assertEqual(preview["selectable"], [0,1,2])
        self.assertEqual(preview["redactions"], 1)
        args = dict(raw=raw, ns="test", source="export", selected=[0,1,2],
                    preview_id=preview["preview_id"], approved=True)
        self.assertTrue(self.call("chat_import", dict(args, raw=raw+" changed"))["isError"])
        self.assertEqual(self.ok("memory_list", dict(ns="test"))["total"], 0)
        r = self.ok("chat_import", args)
        self.assertTrue(r["preview_checked"])
        self.assertEqual((r["added"],r["duplicates"]), (2,1))
        self.assertNotIn("Demo User", str(self.ok("memory_list",dict(ns="test"))))

    def test_equations_and_unverified(self):
        body = ("157 × 24 = 3,668\n157 x 24 = 3,768\n(10 - 3) * 2 = 14\n"
                "1,00,000 + 0.1 = 100000.1\n1/3 = 0.333\n1/0=1\n2^3=8\n2,4=24\n"
                "5 + -2 = 3\n0.1 + 0.2 = 0.3\nfoo=bar\nA chair")
        r = self.ok("answer_review", dict(body=body, required=["AI","chair"]))
        self.assertEqual(r["missing_phrases"], ["AI"])
        self.assertEqual(r["unchecked_equation_lines"], [8,11])
        self.assertEqual([v["exact_match"] for v in r["arithmetic"]],
                         [False,True,True,True,False,False,True,True,True])
        self.assertEqual(r["arithmetic"][0]["computed"], "3768")
        self.assertEqual(r["arithmetic"][4]["computed"], "1/3")
        self.assertEqual(r["error_count"], 3)

    def test_equation_bound(self):
        r = self.ok("answer_review", dict(body="1+1=2\n"*50))
        self.assertEqual((len(r["arithmetic"]),r["unchecked_count"]), (30,20))

    def test_generated_math(self):
        for a in range(-10,11):
            for b in range(-10,11):
                self.assertEqual(review.calculate(f"({a} + {b}) × 3"), (a+b)*3)
                self.assertEqual(review.calculate(f"{a} - {b} × 3"), a-b*3)
                if b:
                    self.assertEqual(review.calculate(f"{a} / {b} × {b}"), a)

    def test_evidence_followup(self):
        item = dict(claim="AI", source="Sheet", excerpt="Chair", relation="supports")
        r = self.ok("review_evidence", dict(items=[item,item,dict(claim="AI")]))["claims"][0]
        self.assertEqual(r["distinct_source_labels"], 1)
        self.assertEqual(len(r["sources"]), 1)
        self.assertTrue(r["needs_follow_up"])
        self.assertFalse(r["sources"][0]["verbatim"])
        proof = self.ok("proof_of_work", dict(items=[dict(requirement="Compile", expected="pass")]))
        self.assertEqual(proof["follow_up"], ["Compile"])
        self.assertEqual(proof["checks"][0]["missing_fields"], ["artifact","observed"])

    def test_prompt_and_comparison(self):
        draft = self.ok("prompt_review", dict(goal="Build", criteria="Test\nMeasure"))
        self.assertEqual(draft["acceptance_checks"], ["Test","Measure"])
        self.assertIn("[specify]", draft["template"])
        a = dict(name="A", answer="AI", input_per_million=0, output_per_million=.00001)
        args = dict(options=[a,dict(a,name="B"),dict(name="C",answer="AI")],
                    required=["AI"], input_tokens=1,output_tokens=1)
        r = self.ok("compare_answers", args)
        self.assertEqual(r["equal_lowest_cost"], ["A","B"])
        self.assertEqual(r["unknown_prices"], ["C"])
        self.assertIsNone(self.ok("compare_answers", dict(args,budget=0))["lowest_known_cost_meeting_phrases"])

    def test_scenario_comparison(self):
        a = dict(name="First", units=100, value_per_unit=500, cost_per_unit=300, overhead=5000)
        b = dict(a, name="Second",units=500)
        c = dict(a, name="Loss",value_per_unit=0)
        rows = self.ok("what_if", dict(scenarios=[a,b,c]))["scenarios"]
        self.assertEqual(float(rows[1]["net_change_vs_first"]),80000)
        self.assertEqual(float(rows[1]["margin_percent"]),38)
        self.assertEqual(rows[0]["break_even_units"],25)
        self.assertIsNone(rows[2]["margin_percent"])
        self.assertIsNone(rows[2]["break_even_units"])

    def test_duplicate_fields(self):
        a = dict(document="invoice",location="A1",key="amount",value="100")
        rows = [a, dict(a,document="copy"), dict(a,key="ID"),dict(a,key="ID",location="B2",value="101")]
        report = self.ok("document_check", dict(fields=rows))
        self.assertEqual(report["matched_keys"], ["amount"])
        self.assertTrue(report["repeated_fields"][0]["conflicting"])

    def test_report(self):
        self.assertIsNone(self.ok("performance_report")["handler_ms"]["p95"])
        self.ok("privacy_scan", dict(body="Name: Demo User"))
        self.ok("answer_review", dict(body="Test"))
        result = self.ok("performance_report", dict(outcomes=[dict(completed=True)]))
        self.assertEqual(result["backend_version"],"1.10.1")
        self.assertEqual(result["distinct_tools"], 2)
        self.assertEqual(result["per_tool"]["privacy_scan"]["sample"], 1)
        self.assertGreaterEqual(result["handler_ms"]["p95"], result["handler_ms"]["p50"])
        self.assertEqual(result["supplied_sample"]["unrated"], 1)
        self.assertNotIn("Demo User", str(result))
