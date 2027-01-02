"""Synthetic fixtures only: no claim of actual signed APK/RPM verification."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from os_package_manifest import FAMILIES, canonical, generate, parse, verify


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bundle = Path(self.temp.name)
        self.spec = self.fixture("alpine-python")
        for e in self.spec["files"]:
            (self.bundle / e["name"]).write_bytes(("fixture:" + e["name"]).encode())

    def fixture(self, family):
        kind, base, release = FAMILIES[family]
        host = "cdn.alpinelinux.org" if kind == "apk" else "cdn.amazonlinux.com"
        src = "https://" + host + "/v" + release + "/main/"
        old = {"name": "test-package", "version": "1.0-r0", "arch": "x86_64"}
        new = {**old, "version": "1.1-r0"}
        if kind == "rpm":
            old.update(epoch=0, version="1.0", release="1.amzn2023")
            new.update(epoch=0, version="1.1", release="1.amzn2023")
        return {"schema": 1, "family": family, "base_reference": base, "platform": "linux/amd64",
                "repository": {"release": release, "allowed_hosts": [host],
                               "metadata": ["index"], "keys": ["vendor.pub"]},
                "before": [old], "after": [new],
                "files": [{"name": "index", "kind": "metadata", "source": src+"index"},
                          {"name": "vendor.pub", "kind": "key", "source": src+"vendor.pub"},
                          {"name": "test."+kind, "kind": "package", "source": src+"test."+kind,
                           "identity": new.copy(), "signer_key": "vendor.pub"}]}

    def approved(self):
        raw = generate(self.spec, self.bundle)
        return raw, hashlib.sha256(raw).hexdigest()

    def test_positive_and_distinct_native_status(self):
        raw, sha = self.approved()
        result = verify(raw, self.bundle, sha)
        self.assertEqual(result["status"], "manifest_and_bytes_verified_only")
        self.assertFalse(result["native_signatures_verified"])
        self.assertFalse(result["transaction_replayed"])
        self.assertEqual(result["added_or_replaced"], 1)
        self.assertEqual(result["removed_or_replaced"], 1)

    def test_tamper_and_manifest_rewrite(self):
        raw, sha = self.approved()
        (self.bundle / "test.apk").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "member mismatch"):
            verify(raw, self.bundle, sha)
        rewritten = generate(self.spec, self.bundle)
        with self.assertRaisesRegex(ValueError, "manifest digest mismatch"):
            verify(rewritten, self.bundle, sha)

    def test_missing_extra_symlink(self):
        raw, sha = self.approved()
        extra = self.bundle / "extra"
        extra.write_text("x")
        with self.assertRaisesRegex(ValueError, "unexpected bundle"):
            verify(raw, self.bundle, sha)
        extra.unlink()
        path = self.bundle / "test.apk"
        path.unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            verify(raw, self.bundle, sha)
        path.symlink_to(self.bundle / "index")
        with self.assertRaisesRegex(ValueError, "non-regular"):
            verify(raw, self.bundle, sha)

    def test_wrong_base_platform_release_and_unsafe_path(self):
        for key, value in (("base_reference", "wrong"), ("platform", "linux/arm64")):
            spec = self.fixture("alpine-python")
            spec[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                generate(spec, self.bundle)
        for field, value in (("release", "3.24"), ("allowed_hosts", ["untrusted.example"])):
            spec = self.fixture("alpine-python")
            spec["repository"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                generate(spec, self.bundle)
        for field, value in (("name", "../escape"), ("source", "https://user:pass@cdn.alpinelinux.org/v3.25/file"),
                             ("signer_key", "missing.pub")):
            spec = self.fixture("alpine-python")
            spec["files"][-1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                generate(spec, self.bundle)

    def test_invalid_inventory_and_duplicate_json(self):
        self.spec["after"].append({"name": "missing", "version": "1", "arch": "x86_64"})
        with self.assertRaisesRegex(ValueError, "declared added"):
            generate(self.spec, self.bundle)
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            parse(b'{"schema":1,"schema":2}')

    def test_rpm_identity_and_no_emulator(self):
        for p in self.bundle.iterdir():
            p.unlink()
        self.spec = self.fixture("al2023")
        for e in self.spec["files"]:
            (self.bundle / e["name"]).write_text(e["name"])
        raw, sha = self.approved()
        self.assertEqual(verify(raw, self.bundle, sha)["family"], "al2023")
        self.spec["after"][0]["name"] = "aws-emulator"
        with self.assertRaisesRegex(ValueError, "not an OS package"):
            generate(self.spec, self.bundle)


if __name__ == "__main__":
    unittest.main()
