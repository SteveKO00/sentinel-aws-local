import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

read_lock = runpy.run_path(str(Path(__file__).with_name("check-python-locks.py")))["read_lock"]


class LockTest(unittest.TestCase):
    def test_exact_and_inherited(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "requirements-dev.lock"
            path.write_text("-r requirements.lock\nPyJWT==2.15.1\npython-dateutil==2.9.0.post0\n")
            self.assertEqual(read_lock(path, {"a": "1"}), {
                "a": "1", "pyjwt": "2.15.1", "python-dateutil": "2.9.0.post0"})

    def test_reject_drift(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "requirements.lock"
            for line in ("", "a>=1", "a==1.*", "a", "-r other.lock", "--index-url https://invalid",
                         "pip==1", "setuptools==1", "a==1\nA==2", "a-b==1\na_b==1"):
                with self.subTest(line=line), self.assertRaises(ValueError):
                    path.write_text(line)
                    read_lock(path)
            for line in ("b==2", "-r requirements.lock\nA==2"):
                with self.subTest(line=line), self.assertRaises(ValueError):
                    path.write_text(line)
                    read_lock(path, {"a": "1"})


if __name__ == "__main__":
    unittest.main()
