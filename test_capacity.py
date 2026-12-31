import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import test_public_release as base
from public_smem.public_memory import DISK_RESERVE, ACCOUNT_BUDGET
from public_smem.public_server import PublicWorkQueue


class Admission(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = base.PublicMemory(folder.name, "https://example.org/", "aa" * 32)

    def test_low_space_preserves_existing_users_and_recovers(self):
        usage = SimpleNamespace(free=DISK_RESERVE + ACCOUNT_BUDGET)
        with patch("public_smem.public_memory.shutil.disk_usage", return_value=usage):
            with self.store.open("first"):
                pass
            with self.assertRaisesRegex(ValueError, "storage"):
                with self.store.open("second"):
                    self.fail()
            with self.store.open("first", read_only=True):
                pass
            usage.free += ACCOUNT_BUDGET
            with self.store.open("second"):
                pass

    def test_operator_caps(self):
        for bad in ("0", "-1", "10001", "", "unlimited"):
            with self.assertRaises(ValueError):
                base.PublicMemory(self.store.root, "issuer", "aa"*32, bad)
        self.assertEqual(base.PublicMemory(self.store.root, "issuer", "aa"*32, "42").max_users, 42)

    def test_auto_can_admit_more_than_fifty_with_space(self):
        for i in range(50):
            (self.store.root / f"{i}.sqlite3").touch()
        with patch("public_smem.public_memory.shutil.disk_usage", return_value=SimpleNamespace(free=2**30)):
            with self.store.open("more"):
                pass


class WorkerBudget(unittest.IsolatedAsyncioTestCase):
    async def test_pressure_and_gradual_recovery(self):
        samples = iter([10, 10, 70, 100, 100, 100, 100])
        q = PublicWorkQueue(4, 2, 1, 1, measure=lambda: next(samples) * 1024**2)
        for t, expected in enumerate((2, 1, 1, 2, 3, 4, 4)):
            q.adjust_workers(t)
            q.adjust_workers(t + 0.25)
            self.assertEqual(q.running.total_tokens, expected)

    async def test_missing_metrics_leave_limits_unchanged(self):
        q = PublicWorkQueue(3, 2, 1, 1, measure=lambda: None)
        async with q.slot("subject"):
            self.assertEqual(q.running.total_tokens, 3)
