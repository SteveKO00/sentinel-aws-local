"""Synthetic local USTAR transport tests; no APK/RPM native signature claim."""
import io
import os
import tarfile
import tempfile
import unittest
from pathlib import Path

from os_package_manifest import FAMILIES, canonical, generate
from os_package_cas import (MAX_ARCHIVE, import_bundle, materialize,
                            reviewed_inputs, sha256)


class CASTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = self.root / "cas"
        self.source = self.root / "source"
        self.source.mkdir()
        self.payload = {"index": b"test metadata", "vendor.pub": b"test key",
                        "demo.apk": b"test package"}
        for name, data in self.payload.items():
            (self.source / name).write_bytes(data)
        _, base, release = FAMILIES["alpine-python"]
        host = "cdn.alpinelinux.org"
        url = "https://" + host + "/v" + release + "/main/"
        old = {"name": "demo", "version": "1.0-r0", "arch": "x86_64"}
        new = {**old, "version": "1.1-r0"}
        spec = {"schema": 1, "family": "alpine-python", "platform": "linux/amd64",
                "base_reference": base,
                "repository": {"release": release, "allowed_hosts": [host],
                               "metadata": ["index"], "keys": ["vendor.pub"]},
                "before": [old], "after": [new],
                "files": [{"name": "index", "kind": "metadata", "source": url + "index"},
                          {"name": "vendor.pub", "kind": "key", "source": url + "vendor.pub"},
                          {"name": "demo.apk", "kind": "package", "source": url + "demo.apk",
                           "identity": new, "signer_key": "vendor.pub"}]}
        self.manifest = generate(spec, self.source)
        self.base = base
        self.archive = self.root / "bundle.tar"
        self.write_tar()
        self.desc = self.descriptor()

    def write_tar(self, entries=None, extra=None, fmt=tarfile.USTAR_FORMAT, mode="w"):
        with tarfile.open(self.archive, mode, format=fmt) as tf:
            for name, data in (list(self.payload.items()) if entries is None else entries):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o777  # extraction must not honor these modes
                tf.addfile(info, io.BytesIO(data))
            if extra is not None:
                tf.addfile(extra, io.BytesIO(b"") if extra.isreg() else None)

    def descriptor(self, **changes):
        raw = self.archive.read_bytes()
        value = {"schema": 1, "format": "ustar", "family": "alpine-python",
                 "platform": "linux/amd64", "base_reference": self.base,
                 "manifest_sha256": sha256(self.manifest), "archive_sha256": sha256(raw),
                 "archive_size": len(raw)}
        value.update(changes)
        return canonical(value)

    def do_import(self, desc=None):
        raw = self.desc if desc is None else desc
        return import_bundle(self.store, self.archive, self.manifest, raw, sha256(raw))

    def do_verify(self):
        return materialize(self.store, self.manifest, self.desc, sha256(self.desc))

    def no_objects(self):
        objects = self.store / "objects" / "sha256"
        self.assertFalse(objects.exists() and any(objects.iterdir()))
        staging = self.store / "staging"
        self.assertFalse(staging.exists() and any(staging.iterdir()))

    def test_import_idempotent_and_fresh_verified_staging(self):
        first = self.do_import()
        self.assertTrue(first["transport_verified"])
        self.assertFalse(first["native_signatures_verified"])
        self.assertFalse(first["transaction_replayed"])
        self.assertEqual(first, self.do_import())
        self.archive.unlink()  # restore without original file
        one, two = self.do_verify(), self.do_verify()
        self.assertNotEqual(one["bundle"], two["bundle"])
        for result in (one, two):
            for name, data in self.payload.items():
                path = Path(result["bundle"]) / name
                self.assertEqual(path.read_bytes(), data)
                self.assertEqual(path.stat().st_mode & 0o777, 0o400)

    def test_archive_digest_and_descriptor_independent(self):
        self.archive.write_bytes(b"X" + self.archive.read_bytes()[1:])
        with self.assertRaisesRegex(ValueError, "archive digest"):
            self.do_import()
        with self.assertRaisesRegex(ValueError, "descriptor digest"):
            reviewed_inputs(self.manifest, self.descriptor(), sha256(self.desc))
        self.no_objects()

    def test_descriptor_identity_manifest_and_limits(self):
        for key, value in (("platform", "linux/arm64"), ("base_reference", "wrong"),
                           ("family", "al2023"), ("manifest_sha256", "a"*64),
                           ("archive_size", MAX_ARCHIVE + 512), ("format", "zip")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.do_import(self.descriptor(**{key: value}))
        self.no_objects()

    def test_member_digest_even_when_transport_rehashed(self):
        entries = list(self.payload.items())
        entries[-1] = ("demo.apk", b"X" * len(self.payload["demo.apk"]))
        self.write_tar(entries)
        with self.assertRaisesRegex(ValueError, "member digest"):
            self.do_import(self.descriptor())
        self.no_objects()

    def test_wrong_member_size(self):
        entries = list(self.payload.items())
        entries[-1] = ("demo.apk", b"longer than the expected package")
        self.write_tar(entries)
        with self.assertRaisesRegex(ValueError, "member size"):
            self.do_import(self.descriptor())
        self.no_objects()

    def test_missing_duplicate_and_extra_members(self):
        good = list(self.payload.items())
        for entries in (good[:-1], good + [good[-1]], good + [("extra", b"x")]):
            with self.subTest(entries=len(entries)):
                self.write_tar(entries)
                with self.assertRaisesRegex(ValueError, "missing|unexpected or duplicate"):
                    self.do_import(self.descriptor())
                self.no_objects()

    def test_path_traversal_absolute_and_nested(self):
        for name in ("../escape", "/escape", "nested/file"):
            with self.subTest(name=name):
                self.write_tar(list(self.payload.items()) + [(name, b"x")])
                with self.assertRaisesRegex(ValueError, "unexpected or duplicate"):
                    self.do_import(self.descriptor())
                self.no_objects()
        self.assertFalse((self.root / "escape").exists())

    def test_unsupported_member_types(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.DIRTYPE,
                     tarfile.FIFOTYPE, tarfile.CHRTYPE, tarfile.BLKTYPE,
                     tarfile.XHDTYPE, tarfile.GNUTYPE_LONGNAME):
            with self.subTest(kind=kind):
                member = tarfile.TarInfo("unsafe")
                member.type = kind
                member.linkname = "demo.apk" if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE) else ""
                self.write_tar(extra=member)
                with self.assertRaisesRegex(ValueError, "unsupported archive"):
                    self.do_import(self.descriptor())
                self.no_objects()

    def test_trailing_truncated_and_bad_header(self):
        good = self.archive.read_bytes()
        end = sum(512 + ((len(v)+511)//512)*512 for v in self.payload.values())
        for data in (good[:end+512], good[:-512] + b"X"*512,
                     good[:148] + b"7777777\0" + good[156:]):
            with self.subTest(size=len(data)):
                self.archive.write_bytes(data)
                with self.assertRaises(ValueError):
                    self.do_import(self.descriptor())
                self.no_objects()

    def test_gnu_and_compressed_archive_rejected(self):
        self.write_tar(fmt=tarfile.GNU_FORMAT)
        with self.assertRaisesRegex(ValueError, "unsupported archive"):
            self.do_import(self.descriptor())
        self.write_tar(mode="w:gz")
        # Size/alignment or header gate, never decompression.
        with self.assertRaises(ValueError):
            self.do_import(self.descriptor())
        self.no_objects()

    def test_cached_corruption_missing_no_repair(self):
        result = self.do_import()
        obj = Path(result["object"])
        obj.chmod(0o600)
        obj.write_bytes(b"X" + obj.read_bytes()[1:])
        with self.assertRaisesRegex(ValueError, "archive digest"):
            self.do_verify()
        with self.assertRaisesRegex(ValueError, "archive digest"):
            self.do_import()
        self.assertTrue(obj.read_bytes().startswith(b"X"))
        obj.unlink()
        with self.assertRaises(FileNotFoundError):
            self.do_verify()
        self.assertFalse(any((self.store / "staging").iterdir()))

    def test_symlink_and_nonregular_inputs(self):
        alias = self.root / "alias"
        alias.symlink_to(self.archive)
        with self.assertRaises(OSError):
            import_bundle(self.store, alias, self.manifest, self.desc, sha256(self.desc))
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        with self.assertRaisesRegex(ValueError, "not a regular"):
            import_bundle(self.store, fifo, self.manifest, self.desc, sha256(self.desc))
        self.no_objects()

    def test_unsafe_store(self):
        self.store.mkdir(mode=0o755)
        self.store.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "private real directories"):
            self.do_import()
        self.store.rmdir()
        self.store.symlink_to(self.source, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "private real directories"):
            self.do_import()


if __name__ == "__main__":
    unittest.main()
