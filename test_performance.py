"""Isolation, invalidation, load and arithmetic regression tests for the MCP service."""
import sqlite3
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import test_public_release as base
from public_smem import intelligence as intel
from public_smem import review


class PowerTests(unittest.TestCase):
    def test_precedence(self):
        for expression, expected in (("2^3",8), ("2**3^2",512), ("-2^2",-4),
                ("(-2)^2",4), ("2^-2",Fraction(1,4)), ("3*2^3+4",28), ("2^64",2**64)):
            self.assertEqual(review.calculate(expression), expected)

    def test_limits(self):
        for expr in ["2^65","2^(-65)","2^0.5","2^^3","0^0","2^2^2^2^2","(999999999^64)^64"]:
            with self.assertRaises(ValueError):
                review.calculate(expr)
        self.assertEqual(review.review("0^-1=0",[],[])["arithmetic"][0]["computed"],"undefined")


class StorageTests(unittest.TestCase):
    setUp, token, rpc, call, ok = (getattr(base.PublicTests, n)
        for n in ("setUp","token","rpc","call","ok"))

    def seed(self, sub, ns="default", expiry=None):
        with self.store.open(sub) as m, m._conn:
            book = intel.Book(m, ns)
            for i in range(20):
                book.save(f"Orchid {sub} {i}", "fact",
                          intel.Details(key=f"key{i}", expires=expiry if i==0 else None))

    def test_cache_identity_scope_and_expiry(self):
        deadline = int(time.time()) + 30
        self.seed("alice", expiry=deadline)
        self.seed("bob")
        with patch.object(intel, "rank", wraps=intel.rank) as ranked:
            args = dict(query="Orchid")
            self.assertEqual(self.ok("memory_search",args)["total_matches"],20)
            latest = self.ok("memory_search",dict(args,top_k=10))
            self.assertEqual(len(latest["memories"]),10)
            self.assertEqual(ranked.call_count,20)
            self.assertEqual(self.ok("memory_search",dict(args,kind="task"))["total_matches"],0)
            self.assertEqual(self.ok("memory_search",dict(args,ns="second"))["total_matches"],0)
            other = self.ok("memory_search",args,self.token("bob"))
            self.assertTrue(all("bob" in x["text"] for x in other["memories"]))
            with patch.object(intel,"now",return_value=deadline):
                self.assertEqual(self.ok("memory_search",args)["total_matches"],19)

    def test_refresh_on_changes_and_delete(self):
        self.seed("alice")
        args = dict(query="Orchid")
        old = self.ok("memory_search",args)["memories"][0]["id"]
        new = self.ok("memory_update",dict(id=old,text="Unique replacement"))["id"]
        self.assertEqual(self.ok("memory_search",args)["total_matches"],19)
        self.assertEqual(self.ok("memory_search",dict(query="replacement"))["memories"][0]["id"],new)
        self.ok("memory_delete", dict(id=new,expected_current_id=new))
        self.assertEqual(self.ok("memory_search",dict(query="replacement"))["total_matches"],0)
        with self.store.open("alice") as m, m._conn:
            intel.Book(m,"default").save("replacement","fact",intel.Details())
        self.assertEqual(self.ok("memory_search",dict(query="replacement"))["total_matches"],1)

    def test_cache_bound_and_no_text(self):
        self.seed("alice")
        cache = intel.Search()
        with self.store.open("alice",read_only=True) as m:
            for i in range(130):
                cache.run(m,"default",["Orchid",str(i)],None,5)
            self.assertEqual(len(cache.cache),128)
            self.assertNotIn("Orchid",str(cache.cache))
            cache.invalidate(m.db_path)
            self.assertFalse(cache.cache)
            with self.assertRaises(sqlite3.OperationalError):
                m._conn.execute("DELETE FROM memories")

    def test_no_durable_slot_for_empty_reads(self):
        self.ok("memory_list", token=self.token("visitor"))
        self.assertFalse(list(Path(self.tmp.name).glob("*.sqlite3")))
        self.store.max_users=1
        self.ok("memory_remember",dict(text="only"))
        with self.assertRaisesRegex(ValueError,"capacity"):
            with self.store.open("bob"):
                self.fail()
        self.assertEqual(self.ok("memory_list")["memories"][0]["text"], "only")

    def test_independent_users(self):
        barrier = threading.Barrier(2,timeout=5)
        def worker(sub):
            with self.store.open(sub):
                barrier.wait()
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(worker,["alice","bob"]))
        self.assertEqual(self.store._locks,{})

    def test_simultaneous_last_slot(self):
        self.store.max_users=1
        barrier = threading.Barrier(6,timeout=5)
        def worker(i):
            barrier.wait()
            try:
                with self.store.open(str(i)):
                    return True
            except ValueError as ex:
                self.assertIn("capacity",str(ex))
                return False
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sum(pool.map(worker,range(6))),1)
        self.assertEqual(len(list(Path(self.tmp.name).glob("*.sqlite3"))),1)

    def test_single_winner_for_two_edits(self):
        mid = self.ok("memory_remember",dict(text="original"))["id"]
        token = self.token()
        barrier = threading.Barrier(2,timeout=5)
        def edit(text):
            barrier.wait()
            return self.call("memory_update",dict(id=mid,text=text),token).get("isError",False)
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(edit,["one","two"])),1)
        self.assertEqual(len(self.ok("memory_history",dict(id=mid))["history"]),2)

    def test_disk_reserve(self):
        with patch("public_smem.public_memory.shutil.disk_usage") as usage:
            usage.return_value.free = 100
            with self.assertRaisesRegex(ValueError,"Insufficient"):
                with self.store.open("new"):
                    self.fail()
        self.assertFalse(list(Path(self.tmp.name).glob("*.sqlite3")))
