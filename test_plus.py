import os
from unittest.mock import patch
import test_public_release as base

class Features(base.unittest.TestCase):
    setUp,token,rpc,call,ok=(getattr(base.PublicTests,n) for n in ("setUp","token","rpc","call","ok"))
    def save(self,text,kind="fact",ns="demo",**meta):
        return self.ok("memory_remember",dict(ns=ns,text=text,type=kind,details=meta))["id"]
    def test_check(self):
        self.save("Green",key="color",source="meeting 7")
        def check(claim): return self.ok("memory_check",dict(ns="demo",key="Color",claim=claim))
        self.assertEqual(check(" green ")["verdict"],"matches_saved")
        self.assertEqual(check("blue")["verdict"],"differs")
        self.assertEqual(check("blue")["evidence"][0]["source"],"meeting 7")
        self.assertEqual(self.ok("memory_check",dict(key="color",claim="Green"))["verdict"],"unknown")
    def test_conflict(self):
        mid=self.save("Blue",key="color")
        self.assertEqual(mid,self.save("Blue",key="color"))
        self.assertFalse(self.ok("memory_remember",dict(ns="demo",text="Green",details={"key":"Color"}))["written"])
        self.assertEqual(self.ok("memory_list",dict(ns="demo"))["total"],1)
    def test_assumption(self):
        mid=self.save("July","assumption",key="launch")
        q=dict(ns="demo",claim="July",key="launch")
        self.assertEqual(self.ok("memory_check",q)["verdict"],"unconfirmed")
        self.ok("memory_update",dict(ns="demo",id=mid,kind="fact"))
        self.assertEqual(self.ok("memory_check",q)["verdict"],"matches_saved")
    def test_resume(self):
        self.save("Horizon","project")
        self.save("Use SQLite","decision",reason="No monthly cost")
        self.save("Bad path","mistake",fix="Use relative path")
        self.save("Build passed","checkpoint",next_step="Run QA")
        r=self.ok("project_resume",dict(ns="demo",full=True))
        self.assertEqual(r["next_step"],"Run QA")
        self.assertEqual(r["project"][0]["text"],"Horizon")
        self.assertEqual(r["decisions"][0]["reason"],"No monthly cost")
        self.assertEqual(r["mistakes_and_fixes"][0]["fix"],"Use relative path")
    def test_tasks(self):
        self.save("Ship","goal",progress=40)
        i=self.save("Test","task",due=100,state="blocked")
        def tasks(): return self.ok("project_resume",dict(ns="demo",full=True))["pending"]
        self.assertTrue(tasks()[0]["overdue"])
        self.ok("memory_update",dict(id=i,ns="demo",details=dict(progress=100)))
        self.assertEqual([r["progress"] for r in tasks()],[40])
    def test_expiry(self):
        with patch("public_smem.intelligence.now",return_value=10):
            i=self.save("temp",key="offer",expires=20)
        self.assertEqual(self.ok("memory_list",dict(ns="demo"))["total"],0)
        self.assertEqual(self.ok("project_resume",dict(ns="demo",full=True))["expired_review"],[i])
        self.assertTrue(self.call("memory_handoff",dict(ns="demo",ids=[i]))["isError"])
        self.assertEqual(self.ok("memory_search",dict(ns="demo",query="temp"))["memories"],[])
    def test_recall(self):
        i=self.save("Green",key="color",aliases=["emerald"])
        for q in ["rang","रंग","colour","emerld"]:
            self.assertEqual(self.ok("memory_search",dict(ns="demo",query=q))["memories"][0]["id"],i)
        self.assertEqual(self.ok("memory_search",dict(ns="demo",query="hue",related=["color"]))["memories"][0]["id"],i)
    def test_history_restore(self):
        i=self.save("first")
        j=self.ok("memory_update",dict(ns="demo",id=i,text="second"))["id"]
        self.assertTrue(self.call("memory_update",dict(ns="demo",id=i,text="stale"))["isError"])
        k=self.ok("memory_restore",dict(ns="demo",id=j,previous_id=i))
        self.assertEqual(k["version"],3)
        self.assertEqual([r["text"] for r in self.ok("memory_history",dict(ns="demo",id=i))["history"]],["first","second","first"])
    def test_graph_forget(self):
        i=self.save("P","project")
        j=self.save("A","person",links=[i])
        k=self.ok("memory_update",dict(ns="demo",id=i,text="Q"))["id"]
        def graph(): return self.ok("memory_graph",dict(ns="demo",id=j))
        self.assertIn(k,[r["id"] for r in graph()["nodes"]])
        self.assertEqual(self.ok("memory_delete",dict(ns="demo",id=i))["versions_removed"],2)
        self.assertEqual(graph()["edges"],[])
        self.assertEqual(self.ok("memory_history",dict(ns="demo",id=j))["history"][0]["links"],[])
    @patch.dict(os.environ,{"SMEM_ENABLE_VAULT":"true"})
    def test_vault(self):
        token=self.token(scope="memory:read memory:write memory:vault")
        space={"ns":"vault_private"}
        i=self.ok("memory_remember",dict(**space,text="private"),token)["id"]
        for tool,args in [("list",{}),("history",{"id":i}),("delete",{"id":i}),("search",{"query":"private"})]:
            self.assertTrue(self.call("memory_"+tool,dict(**space,**args))["isError"])
        self.assertTrue(self.call("memory_handoff",dict(**space,ids=[i]),token)["isError"])
        self.assertEqual(self.ok("memory_list",space,token)["total"],1)
    @patch.dict(os.environ,{"SMEM_SHARED_NAMESPACES":"demo"})
    def test_multi_client(self):
        self.verifier.extra_readers={"other"}
        i=self.save("Shared")
        tok=self.token(azp="other")
        self.assertEqual(self.ok("memory_list",dict(ns="demo"),tok)["total"],1)
        self.assertTrue(self.call("memory_list",dict(ns="work"),tok)["isError"])
        self.assertTrue(self.call("memory_delete",dict(ns="demo",id=i),tok)["isError"])
        self.assertTrue(self.call("memory_remember",dict(ns="demo",text="hi"),tok)["isError"])
    def test_handoff(self):
        i=self.save("Allowed")
        self.save("Other")
        r=self.ok("memory_handoff",dict(ns="demo",ids=[i]))
        self.assertEqual([x["text"] for x in r["records"]],["Allowed"])
    def test_legacy(self):
        with self.store.open("alice") as m: i=m.remember("legacy","demo")
        self.assertEqual(self.ok("memory_list",dict(ns="demo"))["memories"][0]["text"],"legacy")
        self.ok("memory_update",dict(ns="demo",id=i,text="updated",details=dict(key="mynewkey")))
        with self.store.open("alice") as m:
            self.assertNotIn("mynewkey",str([tuple(x) for x in m._conn.execute("SELECT * FROM memories")]))
        self.assertTrue(self.ok("memory_delete",dict(ns="demo",id=i))["deleted"])
    def test_no_cross_links(self):
        i=self.save("Demo")
        self.assertTrue(self.call("memory_remember",dict(ns="other",text="abc",details=dict(links=[i])))["isError"])
    def test_no_restore_between_chains(self):
        i=self.save("A")
        j=self.save("B")
        self.assertTrue(self.call("memory_restore",dict(ns="demo",id=i,previous_id=j))["isError"])
    def test_sensitive_by_default(self):
        with patch.dict(os.environ,{"SMEM_ENABLE_VAULT":"false"}):
            self.assertTrue(self.call("memory_list",dict(ns="vault_private"),self.token(scope="memory:read memory:vault"))["isError"])
    def test_delete_index(self):
        i=self.save("secret note")
        self.ok("memory_delete",dict(ns="demo",id=i))
        with self.store.open("alice") as m:
            self.assertEqual(m._conn.execute("SELECT count(*) FROM memories_fts WHERE id=?",(i,)).fetchone()[0],0)
    def test_invalid_details(self):
        for details in [dict(progress=150),dict(expires=1),dict(unknown_field=True)]:
            self.assertTrue(self.call("memory_remember",dict(text="test",details=details))["isError"])
