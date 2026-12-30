import json
import unittest
import test_public_release as base

class Workflows(unittest.TestCase):
    setUp,token,rpc,call,ok=(getattr(base.PublicTests,n) for n in ("setUp","token","rpc","call","ok"))

    def test_sources(self):
        a=dict(claim="A",source="page 2",excerpt="A",relation="supports")
        items=[a,dict(a,relation="contradicts"),dict(claim="B",relation="supports"),dict(a,claim="C")]
        result=self.ok("review_evidence",dict(items=items))
        self.assertEqual(result["summary"],dict(conflicting=1,unresolved=1,supported_by_supplied_evidence=1))

    def test_receipts(self):
        first=dict(requirement="Build",expected="OK",observed="OK",artifact="run 5")
        r=self.ok("proof_of_work",dict(items=[first,dict(first,artifact=None),dict(first,observed="ok")]))
        self.assertEqual([v["status"] for v in r["checks"]],["matched","missing","mismatch"])
        self.assertFalse(r["all_matched"])

    def test_intent(self):
        r=self.ok("prompt_review",dict(goal="Write a report",output="Two paragraphs"))
        self.assertIn("Two paragraphs",r["draft"])
        self.assertIn("Context",r["missing"])
        self.assertIsNotNone(r["clarify_if_material"])

    def test_review(self):
        r=self.ok("answer_review",dict(body="Everyone agrees\n157 × 24 = 3668\n1/0=0\n0.1+0.2=0.3",
            perspectives=["buyer"],required=["agrees"]))
        self.assertEqual(r["language_to_review"],["Everyone"])
        self.assertEqual(r["missing_viewpoint_terms"],["buyer"])
        self.assertEqual(r["missing_phrases"],[])
        self.assertEqual(r["arithmetic"][0]["computed"],"3768")
        self.assertEqual([x["exact_match"] for x in r["arithmetic"]],[False,False,True])

    def test_options(self):
        first=dict(name="A",answer="one",input_per_million=0,output_per_million=0)
        opts=[first,dict(first,name="B",answer="two",output_per_million=2),dict(name="C",answer="two")]
        r=self.ok("compare_answers",dict(options=opts,required=["two"],input_tokens=100,output_tokens=500,budget=.002))
        self.assertEqual(r["lowest_known_cost_meeting_phrases"],"B")
        self.assertIsNone(r["comparison"][2]["estimated_cost"])
        self.assertEqual(r["comparison"][1]["estimated_cost"],.001)

    def test_scenarios(self):
        a=dict(name="test",units=10,value_per_unit=5,cost_per_unit=2,overhead=8)
        r=self.ok("what_if",dict(scenarios=[a,dict(a,value_per_unit=1)]))
        self.assertEqual(r["scenarios"][0]["break_even_units"],3)
        self.assertIsNone(r["scenarios"][1]["break_even_units"])

    def test_document(self):
        a=dict(document="pdf",location="p1",key="quantity",value="23")
        r=self.ok("document_check",dict(fields=[a,dict(a,document="sheet",location="B3",value="24")],required=["amount"]))
        self.assertEqual(r["issues"][0]["missing"],["pdf","sheet"])
        self.assertTrue(r["issues"][1]["differs"])

    def test_privacy(self):
        r=self.ok("privacy_scan",dict(body="test@example.org +1 123 456 7890\npassword=dummy"))
        self.assertNotIn("dummy",str(r))
        self.assertEqual(set(r["detected"]),{"number","email","credential"})

    def test_import(self):
        raw=json.dumps({"messages":[{"role":"user","content":"test@example.org"},{"role":"assistant","content":"plan"}]})
        r=self.ok("chat_preview",dict(raw=raw))
        self.assertFalse(r["stored"])
        self.assertNotIn("test@example.org",str(r))
        a=dict(raw=raw,selected=[0],ns="demo",source="demo",approved=False)
        self.assertTrue(self.call("chat_import",a)["isError"])
        self.assertTrue(self.call("chat_import",dict(a,approved=True),self.token(scope="memory:read"))["isError"])
        self.assertEqual(self.ok("memory_list",dict(ns="demo"))["total"],0)
        a["approved"]=True
        self.ok("chat_import",a)
        self.assertEqual(self.ok("chat_import",a)["records"][0]["result"],"already_saved")
        rec=self.ok("memory_list",dict(ns="demo"))["memories"]
        self.assertEqual([(x["type"],x["text"]) for x in rec],[("document","[EMAIL]")])

    def test_formats(self):
        for content in [dict(chat_messages=[dict(sender="human",text="Hello")]),
                        [dict(role="user",parts=[dict(text="Hello")])],
                        dict(mapping=dict(a=dict(message=dict(author=dict(role="user"),content=dict(parts=["Hello"]))),
                                          b=dict(message=dict(content="discarded"))),current_node="a")]:
            rows=self.ok("chat_preview",dict(raw=json.dumps(content)))["messages"]
            self.assertEqual([x["preview"] for x in rows],["Hello"])

    def test_undo(self):
        first=self.ok("memory_remember",dict(text="one"))
        second=self.ok("memory_update",dict(id=first["id"],text="two"))
        a=dict(id=second["id"],ns="default")
        self.assertTrue(self.call("undo_change",a,self.token(scope="memory:read"))["isError"])
        self.assertEqual(self.ok("undo_change",a)["version"],3)
        self.assertEqual(self.ok("memory_list")["memories"][0]["text"],"one")
        self.assertTrue(self.call("undo_change",a)["isError"])

    def test_undo_preview(self):
        args=dict(target="draft",before="A",after="B",current="C")
        self.assertNotIn("replacement",self.ok("undo_preview",args))
        self.assertEqual(self.ok("undo_preview",dict(args,current="B"))["replacement"],"A")

    def test_feedback_routine(self):
        a=dict(topic="length",preference="Short",ns="test",approved=True)
        i=self.ok("preference_feedback",a)["id"]
        self.assertTrue(self.call("preference_feedback",dict(a,approved=False))["isError"])
        self.ok("preference_feedback",dict(a,previous=i,preference="Long"))
        self.ok("memory_remember",dict(text="Task",ns="test",type="task",details=dict(state="blocked")))
        r=self.ok("project_run",dict(ns="test",steps=["resume","alerts","profile","review"]))["results"]
        self.assertEqual(r["profile"][0]["preference"],"Long")
        self.assertEqual(r["alerts"]["alerts"][0]["flags"],["blocked"])
        self.assertEqual(len(r["review"]["open_without_due"]),1)

    def test_audit(self):
        self.ok("memory_remember",dict(text="Hidden content",ns="private"))
        self.ok("privacy_scan",dict(body="Another string"))
        r=self.ok("performance_report")
        self.assertEqual(r["sample"],2)
        self.assertGreaterEqual(r["mean_handler_ms"],0)
        for s in ("Hidden content","Another string","private"): self.assertNotIn(s,str(r))
        self.assertEqual(self.ok("performance_report",token=self.token(sub="bob"))["sample"],0)

    def test_dashboard_sample(self):
        self.ok("proof_of_work",dict(items=[dict(requirement="deploy",expected="ok")]))
        result=self.ok("performance_report",dict(outcomes=[dict(completed=True,correct=True,cost=.5),
            dict(completed=True,correct=False),dict(completed=False)]))
        self.assertEqual(result["proof_counts"],{"missing":1})
        self.assertEqual(result["supplied_sample"]["accuracy"],.5)
        self.assertEqual(result["supplied_sample"]["known_cost"],.5)
        self.assertNotIn("supplied_sample",self.ok("performance_report"))

    def test_empty_import_and_oversize(self):
        for raw in ("[]","x"*2001):
            self.assertTrue(self.call("chat_import",dict(ns="test",raw=raw,selected=[0],source="demo",approved=True))["isError"])
        self.assertEqual(self.ok("memory_list",dict(ns="test"))["total"],0)

    def test_review_with_read_scope(self):
        read=self.token(scope="memory:read")
        self.assertTrue(self.call("preference_feedback",dict(ns="test",topic="style",preference="short",approved=True),read)["isError"])
        self.assertTrue(self.call("project_run",dict(ns="vault_test",steps=["profile"]),read)["isError"])
        self.assertEqual(self.ok("answer_review",dict(body="157 × 24 = 3768"),read)["arithmetic"][0]["exact_match"],True)
