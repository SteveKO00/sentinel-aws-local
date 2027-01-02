"""Candidate schema tests and optional destructive controls on disposable copies."""
import argparse
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import alpine_cas as ac
from alpine_cas import cas, m

PYTHON, TERRAFORM = "alpine-python", "alpine-terraform"


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.inputs, self.desc, self.data = ac.controls(PYTHON)
        self.key = next(e for e in self.data["files"] if e["kind"] == "key")
        self.binsh = next(e for e in self.data["files"] if e["name"].startswith("busybox-binsh-"))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_two_pinned_candidates(self):
        for family, count, upgrades in ((PYTHON, 29, 8), (TERRAFORM, 39, 10)):
            raw, desc, data = ac.controls(family)
            self.assertEqual(len(data["before"]), count)
            self.assertEqual(len(data["files"]), upgrades + 3)
            self.assertEqual(m.validate(data), dict(added_or_replaced=upgrades, removed_or_replaced=upgrades))
            self.assertEqual(raw[0], m.canonical(data))
            self.assertEqual(raw[1], m.canonical(desc))

    def test_descriptor_swap_and_rewrite(self):
        other, _, _ = ac.controls(TERRAFORM)
        with self.assertRaisesRegex(ValueError, "descriptor digest"):
            cas.reviewed_inputs(other[0], other[1], self.inputs[2])
        with self.assertRaisesRegex(ValueError, "manifest digest"):
            cas.reviewed_inputs(other[0], self.inputs[1], self.inputs[2])
        self.binsh["sha256"] = "0" * 64
        raw = m.canonical(self.data)
        forged = m.canonical(dict(self.desc, manifest_sha256=cas.sha256(raw)))
        with self.assertRaisesRegex(ValueError, "descriptor digest"):
            cas.reviewed_inputs(raw, forged, self.inputs[2])

    def test_only_literal_signer_origin(self):
        for url in ("file:///tmp/vendor.pub", self.key["source"] + ".bak", self.binsh["source"]):
            self.key["source"] = url
            with self.assertRaisesRegex(ValueError, "key provenance"):
                m.validate(self.data)

    def test_repo_and_header_architectures(self):
        self.assertEqual((self.binsh["identity"]["arch"], self.binsh["header_arch"]), ("x86_64", "noarch"))
        self.binsh["header_arch"] = "x86_64"
        with self.assertRaisesRegex(ValueError, "header"):
            m.validate(self.data)
        self.binsh["header_arch"] = "noarch"
        self.binsh["index_identity"] = self.binsh["sha256"]
        with self.assertRaisesRegex(ValueError, "index identity"):
            m.validate(self.data)

    def test_virtual_package_cannot_change_or_become_file(self):
        self.assertFalse(m.filename(".python-rundeps"))
        self.data["after"].remove(m.PYTHON_VIRTUAL)
        with self.assertRaisesRegex(ValueError, "virtual dependency"):
            m.validate(self.data)
        self.data["after"].append(dict(m.PYTHON_VIRTUAL, version="0"))
        with self.assertRaisesRegex(ValueError, "invalid package"):
            m.validate(self.data)

    def test_repository_mixing_and_traversal(self):
        source = self.binsh["source"]
        for url in (source.replace("v3.25", "v3.24"), source.replace("/main/", "/main/../main/"),
                    source.replace("cdn.", "dl-cdn.")):
            self.binsh["source"] = url
            with self.assertRaises(ValueError):
                m.validate(self.data)

    def test_missing_backup_no_download_or_partial_store(self):
        with patch.object(ac.apk, "fetch", side_effect=AssertionError), patch.object(ac.apk, "native") as run:
            with self.assertRaises(FileNotFoundError):
                ac.recover(PYTHON, self.root, self.root / "missing.tar")
            run.assert_not_called()
            self.assertEqual(list(self.root.iterdir()), [])

    def test_restore_never_overwrites(self):
        existing = self.root / PYTHON
        existing.mkdir()
        (existing / "sentinel").write_text("unchanged")
        with self.assertRaisesRegex(ValueError, "fresh"):
            ac.recover(PYTHON, self.root, self.root / "archive")
        self.assertEqual((existing / "sentinel").read_text(), "unchanged")

    def test_backup_is_independent_and_exclusive(self):
        source, backup = self.root / "original", self.root / "copy"
        source.write_bytes(b"fixture")
        desc = dict(archive_size=7, archive_sha256=cas.sha256(b"fixture"))
        ac.backup_object(source, backup, desc)
        with self.assertRaises(FileExistsError):
            ac.backup_object(source, backup, desc)
        source.write_bytes(b"changed")
        self.assertEqual(backup.read_bytes(), b"fixture")

    def test_offline_native_container(self):
        with patch("subprocess.run") as call:
            call.return_value.returncode = 0
            ac.apk.native("base", self.root, "indexes", "version", "url")
            args = call.call_args.args[0]
            self.assertIn("--pull=never", args)
            self.assertEqual(args[args.index("--network") + 1], "none")
            self.assertIn(f"{self.root}:/input:ro", args)


def drill(family, backup):
    """Require specific transport errors before any Docker invocation."""
    inputs, desc, _ = ac.controls(family)
    other = TERRAFORM if family == PYTHON else PYTHON
    with tempfile.TemporaryDirectory() as tmp, patch.object(ac.apk, "fetch", side_effect=AssertionError), \
            patch.object(ac.apk, "native", side_effect=AssertionError):
        root = Path(tmp)
        # Positive transport check prevents a pre-corrupted archive passing the controls.
        cas.snapshot(backup, root / "checked", desc)
        damaged = root / "damaged.tar"
        damaged.write_bytes(backup.read_bytes())
        with damaged.open("r+b") as stream:
            stream.seek(512)
            value = stream.read(1)
            stream.seek(512)
            stream.write(bytes([value[0] ^ 1]))
        for target, path, error, reason in (
            (family, damaged, ValueError, "archive digest mismatch"),
            (family, root / "missing", FileNotFoundError, ""),
            (other, backup, ValueError, "archive size mismatch"),
        ):
            with unittest.TestCase().assertRaisesRegex(error, reason):
                ac.recover(target, root, path)
            m.require(not (root / target).exists(), "failed restore published a store")
        # A native failure after a valid archive must also leave no visible store.
        with patch.object(ac.apk, "native", side_effect=ValueError("simulated native failure")):
            with unittest.TestCase().assertRaisesRegex(ValueError, "simulated native failure"):
                ac.recover(family, root, backup)
        m.require(not (root / family).exists(), "native failure published a store")
        obj = Path(cas.import_bundle(root / family, backup, *inputs)["object"])
        obj.chmod(0o600)
        obj.write_bytes(damaged.read_bytes())
        with unittest.TestCase().assertRaisesRegex(ValueError, "archive digest mismatch"):
            ac.recover(family, root)
        m.require(m.hash_file(backup) == (desc["archive_size"], desc["archive_sha256"]), "backup changed")
    print(f"{family}: missing, damaged, wrong-family, simulated native failure and damaged CAS rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--drill", choices=ac.REFERENCES)
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    if args.drill and args.backup:
        drill(args.drill, args.backup)
    elif args.drill or args.backup:
        parser.error("--drill and --backup must be supplied together")
    else:
        unittest.main()
