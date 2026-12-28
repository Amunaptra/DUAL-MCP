"""Tests for sessions.py; LOCALAPPDATA is redirected to a temp folder, the real store is never touched."""
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from unittest import mock

import sessions

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = ("claude", "codex", "D:\\PROJECT\\DUAL", "inceleme")
SID = "0198c0de-aaaa-4bbb-8ccc-0123456789ab"
CHILD = ("import sessions\n"
         "try:\n"
         "    with sessions.slot('claude', 'codex', 'D:\\\\PROJECT\\\\DUAL', 'inceleme') as s:\n"
         "        print(s.sid)\n"
         "except sessions.Busy:\n"
         "    print('busy')\n")


class SessionsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.path = os.path.join(tmp.name, "DUAL-MCP", "sessions.sqlite3")

    def at(self, moment):
        return mock.patch.object(sessions.time, "time", return_value=float(moment))

    def test_save_resume_and_exact_partition(self):
        with sessions.slot(*KEY) as s:
            self.assertIsNone(s.sid)
            self.assertTrue(s.save(SID.upper()))
            self.assertEqual(s.sid, SID)
        self.assertTrue(os.path.isfile(self.path))
        with sessions.slot(*KEY) as s:
            self.assertEqual(s.sid, SID)
        for index, other in enumerate(("codex", "agy", "d:\\project\\dual", "inceleme ")):
            changed = KEY[:index] + (other,) + KEY[index + 1:]
            with sessions.slot(*changed) as s:
                self.assertIsNone(s.sid, changed)

    def test_same_key_is_blocked_until_released(self):
        with sessions.slot(*KEY):
            with self.assertRaises(sessions.Busy):
                sessions.slot(*KEY).__enter__()
            with sessions.slot("claude", "agy", *KEY[2:]):  # other peer runs in parallel
                pass
            results = []
            threads = [threading.Thread(target=lambda: results.append(self.blocked())) for _ in range(5)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(results, [True] * 5)
        self.assertFalse(self.blocked())

    def blocked(self):
        try:
            with sessions.slot(*KEY):
                return False
        except sessions.Busy:
            return True

    def test_lock_holds_across_processes(self):
        def child():
            done = subprocess.run([sys.executable, "-c", CHILD], cwd=HERE, env=dict(os.environ),
                                  capture_output=True, text=True, timeout=60)
            return done.stdout.strip()
        with sessions.slot(*KEY) as s:
            self.assertEqual(child(), "busy")
            s.save(SID)
        self.assertEqual(child(), SID)

    def test_stale_lease_is_recovered_and_old_holder_cannot_write(self):
        with sessions.slot(*KEY) as s:
            s.save(SID)
        with self.at(1000):
            crashed = sessions.slot(*KEY).__enter__()  # never released
        with self.at(1000+sessions.STALE-1), self.assertRaises(sessions.Busy):
            sessions.slot(*KEY).__enter__()
        with self.at(1000+sessions.STALE+1):
            taker = sessions.slot(*KEY).__enter__()
            self.assertEqual(taker.sid, SID)
            self.assertFalse(crashed.save(str(uuid.uuid4())))  # lost lease: no overwrite
            crashed.__exit__(None, None, None)  # and no release of the new holder's lease
            with self.assertRaises(sessions.Busy):
                sessions.slot(*KEY).__enter__()
            taker.__exit__(None, None, None)
            with sessions.slot(*KEY) as s:
                self.assertEqual(s.sid, SID)

    def test_no_open_transaction_while_held_and_failure_saves_nothing(self):
        with self.assertRaises(RuntimeError):
            with sessions.slot(*KEY):
                other = sqlite3.connect(self.path, timeout=0, isolation_level=None)
                other.execute("BEGIN IMMEDIATE")  # would raise "database is locked" if we held one
                other.execute("ROLLBACK")
                other.close()
                raise RuntimeError("model başarısız")
        self.assertFalse(self.blocked())  # lease released despite the exception
        con = sqlite3.connect(self.path)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)  # unsaved rows are dropped
        columns = [row[1] for row in con.execute("PRAGMA table_info(sessions)")]
        con.close()
        self.assertEqual(columns, ["host", "peer", "project", "task", "sid", "updated", "lease", "leased"])

    def test_recent_lists_last_twenty_for_host_and_project(self):
        self.assertEqual(sessions.recent("claude", KEY[2]), [])
        self.assertFalse(os.path.exists(self.path))  # listing does not create the store
        sids = [str(uuid.uuid4()) for _ in range(25)]
        for index, sid in enumerate(sids):
            with self.at(5000 + index), sessions.slot("claude", "codex", KEY[2], f"görev {index}") as s:
                s.save(sid)
        for host, project in (("codex", KEY[2]), ("claude", "D:\\other")):
            with sessions.slot(host, "agy", project, "başka") as s:
                s.save(SID)
        with sessions.slot("claude", "agy", KEY[2], "kaydedilmedi"):
            pass
        rows = sessions.recent("claude", KEY[2])
        self.assertEqual(len(rows), 20)
        self.assertEqual([row["sid"] for row in rows], sids[:4:-1])
        self.assertEqual(rows[0], {"peer": "codex", "task": "görev 24", "sid": sids[24], "updated": 5024.0})

    def test_bad_input_and_broken_store(self):
        with self.assertRaises(TypeError):
            sessions.slot("claude", "codex", None, "t")
        with sessions.slot(*KEY) as s:
            for bad in ("not-a-uuid", "", None, 5):
                with self.assertRaises(ValueError):
                    s.save(bad)
        self.assertEqual(sessions.recent(KEY[0], KEY[2]), [])
        with open(self.path, "wb") as handle:
            handle.write(b"this is not a sqlite database, just bytes " * 50)
        with self.assertRaises(sessions.SessionError):
            sessions.slot(*KEY).__enter__()
        with self.assertRaises(sessions.SessionError):
            sessions.recent(KEY[0], KEY[2])


if __name__ == "__main__":
    unittest.main()
