"""Authenticated offline MCP regression tests. Only generated identities and synthetic data."""
import json
import time
import unittest

import test_public_release as base
from public_smem import intelligence as intel


class LanguageProvenanceTests(unittest.TestCase):
    setUp, token, rpc, call, ok = (getattr(base.PublicTests, name)
                                  for name in ("setUp", "token", "rpc", "call", "ok"))

    def save(self, text, *, ns="demo", kind="fact", token=True, **details):
        return self.ok("memory_remember",
                       dict(text=text, ns=ns, type=kind, details=details), token)["id"]

    def search(self, query, *, ns="demo", token=True, **args):
        return self.ok("memory_search", dict(ns=ns, query=query, top_k=10, **args), token)

    def history(self, mid):
        return self.ok("memory_history", dict(id=mid, ns="demo"))["history"]

    def test_favorite_fruit_cross_language_and_precision(self):
        mango = self.save("favorite fruit mango")
        self.save("favorite color blue")
        self.save("fruit basket")
        self.save("project Mango shipping")
        self.save("favorite vegetable spinach")
        self.save("favorite fruit guava", ns="other")
        self.save("favorite fruit pear", token=self.token("bob"))
        for q in ("pasandida phal", "पसंदीदा फल", "pasandeeda fal",
                  "पसन्दीदा फलों", "favorite fruit", "FAVOURITE FRUIT",
                  "मेरे पसंदीदा फल क्या है?", "pasandida FRUIT", "ＦＡＶＯＲＩＴＥ fruit",
                  "mera pasand ka phal", "प्रिय फल"):
            with self.subTest(query=q):
                result = self.search(q)
                self.assertEqual([r["id"] for r in result["memories"]], [mango])
                self.assertEqual(result["total_matches"], 1)
        self.assertEqual(self.search("unknown topic")["total_matches"], 0)
        self.assertEqual(self.search("favorite fruit orange")["total_matches"], 0)

    def test_exact_ranking_and_aliases(self):
        exact = self.save("पसंदीदा फल")
        self.save("favorite fruit mango")
        alias = self.save("Mango", aliases=["pasandida phal"])
        self.assertEqual(self.search("पसंदीदा फल")["memories"][0]["id"], exact)
        self.assertEqual(self.search("pasandida phal")["memories"][0]["id"], alias)
        for q, mid in (("पसंदीदा फल", exact), ("pasandida phal", alias)):
            self.assertIn("exact", self.search(q)["memories"][0]["match_methods"])
            self.assertEqual(self.search(q, kind="task")["total_matches"], 0)

    def test_reverse_search_transliteration_and_unicode(self):
        hindi = self.save("पसंदीदा फल आम")
        name = self.save("कमल")
        self.save("आम आदमी")
        place = self.save("क़िला")
        for query, mid in (("favorite fruit", hindi), ("favorite fruit mango", hindi),
                           ("kamal", name), ("क़िला", place), ("qilaa", place)):
            result = self.search(query)
            self.assertEqual(result["memories"][0]["id"], mid)
            self.assertEqual(result["total_matches"], 1)
        self.assertIn("transliteration", self.search("kamal")["memories"][0]["match_methods"])

    def test_expiry_scope_and_update_cache(self):
        mango = self.save("favorite fruit mango")
        for i in range(16):
            self.save(f"Synthetic inventory item {i}")
        self.save("favorite fruit peach", ns="other")
        self.save("favorite fruit pear", token=self.token("bob"))
        self.assertEqual(self.search("पसंदीदा फल")["total_matches"], 1)
        self.assertEqual(self.search("पसंदीदा फल")["memories"][0]["id"], mango)
        self.assertNotEqual(self.search("पसंदीदा फल", token=self.token("bob"))["memories"][0]["id"], mango)
        updated = self.ok("memory_update", dict(ns="demo", id=mango, text="favorite color green"))["id"]
        self.assertEqual(self.search("पसंदीदा फल")["total_matches"], 0)
        self.assertEqual(self.search("पसंदीदा रंग")["memories"][0]["id"], updated)
        self.ok("memory_delete", dict(ns="demo", id=updated, expected_current_id=updated))
        self.assertEqual(self.search("पसंदीदा रंग")["total_matches"], 0)

    def test_correction_provenance_default_explicit_and_noop(self):
        first = self.save("favorite fruit mango", key="favorite.fruit",
                          source="synthetic original notebook", aliases=["fruit preference"])
        second = self.ok("memory_update", dict(ns="demo", id=first, text="favorite fruit guava"))
        third = self.ok("memory_update", dict(ns="demo", id=second["id"],
                        text="favorite fruit papaya", details={"source": "verified synthetic revision"}))
        self.assertEqual(second["correction_source"], "user correction")
        self.assertEqual(third["correction_source"], "verified synthetic revision")
        history = self.history(first)
        self.assertEqual([r["version"] for r in history], [3, 2, 1])
        self.assertEqual([r["source"] for r in history], ["synthetic original notebook"] * 3)
        self.assertEqual([r["original_source"] for r in history], ["synthetic original notebook"] * 3)
        self.assertEqual([r["correction_source"] for r in history],
                         ["verified synthetic revision", "user correction", None])
        self.assertEqual([r["prev_id"] for r in history], [second["id"], first, None])
        self.assertEqual([r["status"] for r in history], ["active", "superseded", "superseded"])
        self.assertEqual([r["text"] for r in history],
                         ["favorite fruit papaya", "favorite fruit guava", "favorite fruit mango"])
        for row in history:
            self.assertEqual(row["key"], "favorite.fruit")
            self.assertEqual(row["aliases"], ["fruit preference"])
        row = self.search("pasandida phal")["memories"][0]
        self.assertEqual(row["original_source"], history[0]["original_source"])
        self.assertEqual(row["correction_source"], history[0]["correction_source"])
        self.assertEqual(self.ok("memory_list", dict(ns="demo"))["memories"][0]["source"], history[0]["source"])
        same = self.ok("memory_update", dict(ns="demo", id=third["id"], text=" favorite fruit papaya "))
        self.assertEqual(same["result"], "unchanged")
        self.assertEqual(len(self.history(first)), 3)
        self.assertTrue(self.call("memory_update", dict(ns="other", id=third["id"], text="wrong"))["isError"])
        self.assertTrue(self.call("memory_update", dict(ns="demo", id=third["id"], text="wrong"),
                                  self.token("bob"))["isError"])

    def test_restore_and_link_cleanup_preserve_provenance(self):
        link = self.save("synthetic linked note")
        first = self.save("Blue", source="fictional origin", links=[link])
        second = self.ok("memory_update", dict(ns="demo", id=first, text="Green",
                        details={"source": "fictional correction"}))["id"]
        self.ok("memory_delete", dict(ns="demo", id=link, expected_current_id=link))
        self.assertEqual(self.history(second)[0]["correction_source"], "fictional correction")
        self.assertEqual(self.history(second)[0]["links"], [])
        restore = self.ok("memory_restore", dict(ns="demo", id=second, previous_id=first))
        self.assertEqual(restore["restored_from"], first)
        current = self.history(first)[0]
        self.assertEqual(current["source"], "fictional origin")
        self.assertEqual(current["correction_source"], "user restore")
        self.assertEqual(current["text"], "Blue")
        self.assertEqual(current["event"], "restored")

    def test_source_only_and_metadata_only_versions(self):
        first = self.save("Synthetic task", kind="task", source="original fictional label")
        second = self.ok("memory_update", dict(ns="demo", id=first,
                        details={"source": "reviewed fictional log"}))
        self.assertEqual(second["version"], 2)
        self.assertEqual(second["correction_source"], "reviewed fictional log")
        same = self.ok("memory_update", dict(ns="demo", id=second["id"],
                      details={"source": "reviewed fictional log"}))
        self.assertEqual(same["result"], "unchanged")
        third = self.ok("memory_update", dict(ns="demo", id=second["id"], details={"state": "done"}))
        self.assertEqual(third["correction_source"], "user update")
        history = self.history(first)
        self.assertEqual([r["source"] for r in history], ["original fictional label"] * 3)
        self.assertEqual(history[0]["progress"], 100)
        self.assertEqual(history[2]["state"], "open")
        handoff = self.ok("memory_handoff", dict(ns="demo", ids=[third["id"]], redacted=True))
        self.assertNotIn("original fictional label", str(handoff))
        self.assertNotIn("reviewed fictional log", str(handoff))

    def test_plain_legacy_origin_and_unknown_correction_label(self):
        # A legacy update sometimes inherited the first source without
        # recording a distinct correction label. Don't invent attribution.
        with self.store.open("alice") as m, m._conn:
            first=m.save("Synthetic original", ns="demo", source="legacy notebook")
            second=m.update(first, "Synthetic corrected", ns="demo", source="legacy notebook")
        hist = self.history(second)
        self.assertEqual(hist[0]["source"], "legacy notebook")
        self.assertEqual(hist[0]["legacy_source"], "legacy notebook")
        self.assertIsNone(hist[0]["correction_source"])
        updated=self.ok("memory_update", dict(ns="demo", id=second, text="Synthetic final"))
        self.assertEqual(updated["original_source"], "legacy notebook")
        self.assertEqual(updated["correction_source"], "user correction")

    def test_legacy_chain_read_upgrade_and_metadata_encryption(self):
        # Reproduce the old sb3 format exactly, including its overwritten source.
        with self.store.open("alice") as m, m._conn:
            for n, (mid, prev, label, text) in enumerate((
                ("a0000001", None, "original synthetic source", "favorite fruit mango"),
                ("a0000002", "a0000001", "user correction", "favorite fruit guava"),
                ("a0000003", "a0000002", "user correction", "favorite fruit papaya"),
            ), 1):
                stamp = int(time.time()*1000)+n
                meta = intel.Details(source=label, key="fruit").model_dump()
                m._conn.execute("""INSERT INTO memories
                    (id,ns,type,content,version,prev_id,status,source,ts,updated_ts)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (mid,"demo","fact",m.crypto.encrypt(text),n,prev,
                     "active" if n==3 else "superseded",
                     "sb3:"+m.crypto.encrypt(json.dumps(meta)),stamp,stamp))
            original = [r["source"] for r in m._conn.execute("SELECT source FROM memories ORDER BY version")]
            self.assertTrue(all(v.startswith("sb3:") for v in original))
            self.assertNotIn("original synthetic source", str(original))
        row = self.search("पसंदीदा फल")["memories"][0]
        self.assertEqual(row["original_source"], "original synthetic source")
        self.assertEqual(row["correction_source"], "user correction")
        self.assertEqual(row["legacy_source"], "user correction")
        with self.store.open("alice", read_only=True) as m:
            self.assertEqual([r["source"] for r in m._conn.execute("SELECT source FROM memories ORDER BY version")], original)
        new = self.ok("memory_update", dict(ns="demo",id="a0000003",text="favorite fruit orange",
                      details={"source":"synthetic revision four"}))
        self.assertEqual(new["version"], 4)
        self.assertEqual(self.history(new["id"])[0]["original_source"], "original synthetic source")
        with self.store.open("alice", read_only=True) as m:
            rows = m._conn.execute("SELECT source FROM memories ORDER BY version").fetchall()
            self.assertEqual([r["source"] for r in rows[:3]], original)
            self.assertNotIn("synthetic revision four", rows[-1]["source"])
            metadata = json.loads(m.crypto.decrypt(rows[-1]["source"][4:]))
            self.assertEqual(metadata["original_source"], "original synthetic source")
            self.assertEqual(metadata["correction_source"], "synthetic revision four")


if __name__ == "__main__":
    unittest.main()
