import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

read_lock = runpy.run_path(str(Path(__file__).with_name("check-python-locks.py")))["read_lock"]
H = " --hash=sha256:" + "a" * 64


class LockTest(unittest.TestCase):
    def test_exact_and_inherited(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "requirements-dev.lock"
            path.write_text("-r requirements.lock\nPyJWT==2.15.1" + H + "\npython-dateutil==2.9.0.post0" + H + "\n")
            self.assertEqual(read_lock(path, {"a": ("1", frozenset({"a" * 64}))}), {
                "a": ("1", frozenset({"a" * 64})), "pyjwt": ("2.15.1", frozenset({"a" * 64})),
                "python-dateutil": ("2.9.0.post0", frozenset({"a" * 64}))})

    def test_reject_drift(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "requirements.lock"
            for line in ("", "a>=1", "a==1.*" + H, "a", "-r other.lock", "--index-url https://invalid",
                         "pip==1" + H, "setuptools==1" + H, "a==1" + H + "\nA==2" + H,
                         "a-b==1" + H + "\na_b==1" + H, "a==1", "a==1 --hash=sha256:abc",
                         "a==1" + H + H, "a==1" + H + " --index-url https://invalid"):
                with self.subTest(line=line), self.assertRaises(ValueError):
                    path.write_text(line)
                    read_lock(path)
            for line in ("b==2" + H, "-r requirements.lock\nA==2" + H):
                with self.subTest(line=line), self.assertRaises(ValueError):
                    path.write_text(line)
                    read_lock(path, {"a": ("1", frozenset({"a" * 64}))})


if __name__ == "__main__":
    unittest.main()
