import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestrator import Store  # noqa: E402


class OrchestratorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))
        self.store.create_employee("researcher")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_employee_files(self):
        root = Path(self.tmp.name) / "employees" / "researcher"
        for name in ("IDENTITY.md", "SOUL.md", "MEMORY.md"):
            self.assertTrue((root / name).exists(), name)
        self.assertTrue((root / "skills").is_dir())

    def test_assign_idempotent_and_single_lease(self):
        a = self.store.assign("researcher", "one", request_id="r1")
        again = self.store.assign("researcher", "one", request_id="r1")
        self.assertEqual(a["code"], again["code"])
        self.store.assign("researcher", "two", request_id="r2")
        claimed = self.store.claim()
        self.assertEqual(claimed["code"], a["code"])
        self.assertIsNone(self.store.claim())  # one account: no parallel claim
        self.store.finish(a["code"], result="ok")
        self.assertEqual(self.store.claim()["prompt"], "two")

    def test_expired_lease_recovers_without_duplicate(self):
        task = self.store.assign("researcher", "work", request_id="r1")
        self.store.claim(lease_seconds=0)
        time.sleep(0.01)
        self.assertEqual(self.store.recover_expired(), 1)
        reclaimed = self.store.claim()
        self.assertEqual(reclaimed["code"], task["code"])
        self.assertEqual(reclaimed["attempts"], 2)
        self.assertEqual(len(self.store.list_tasks()), 1)

    def test_cli_assign_list_status(self):
        home = self.tmp.name
        root = Path(__file__).resolve().parents[1]
        def run(*args):
            r = subprocess.run([sys.executable, "-m", "orchestrator", "--home", home, *args],
                               cwd=root, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            return json.loads(r.stdout)
        run("employee", "writer")
        task = run("assign", "writer", "hello", "--request-id", "x1")
        self.assertEqual(task["status"], "queued")
        self.assertEqual(len(run("list")), 1)
        self.assertEqual(run("status")["tasks"]["queued"], 1)


if __name__ == "__main__":
    unittest.main()
