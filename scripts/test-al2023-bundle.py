"""Offline fixture tests. Real native checks run separately on the pinned base."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import al2023_bundle as b
from al2023_bundle import cas, manifest, rpm


class BundleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "files"
        self.source.mkdir()
        base = "https://cdn.amazonlinux.com/al2023/core/test/"
        old = rpm.identity("demo", 0, "1", "1", "x86_64")
        new = dict(old, version="2")
        self.obs = dict(base_reference=rpm.BASE, releasever=rpm.RELEASE, install=[new], remove=[old])
        primary = b"fixture"
        xml = ('<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="primary">'
               '<location href="repodata/primary.xml.gz"/><size>7</size>'
               f'<checksum type="sha256">{cas.sha256(primary)}</checksum></data></repomd>').encode()
        payloads = {"mirror.list": base.encode(), "repomd.xml": xml, "primary.xml.gz": primary,
                    rpm.KEY.name: b"fixture public key", "demo.rpm": b"fixture rpm"}
        records = {}
        for name, payload in payloads.items():
            (self.source / name).write_bytes(payload)
            records[name] = dict(name=name, size=len(payload), sha256=cas.sha256(payload))
        pkg = records["demo.rpm"]
        pkg.update(identity=new, signer_key_ids=["d832c631"],
                   source="https://cdn.amazonlinux.com/al2023/blobstore/" + pkg["sha256"] + "/demo.rpm")
        self.report = dict(self.obs, status="verified_acquisition_only", selected_baseurl=base,
                           vendor_key_sha256=rpm.KEY_SHA256, native_package_signatures_verified=True,
                           repository_package_checksums_verified=True, installed_inventory_unchanged=True,
                           approved_lock=False, transaction_replayed=False, packages=[pkg],
                           mirrorlist=records["mirror.list"], metadata=[records["repomd.xml"], records["primary.xml.gz"]],
                           repository_root=dict(records["repomd.xml"], source=base+"repodata/repomd.xml"))

    def raw(self):
        return b.candidate(self.report, self.obs, self.obs["remove"], self.source)

    def test_stable_transport_and_independent_reference(self):
        raw = self.raw()
        first = b.pack(self.source, raw, self.root / "one.tar")
        os.utime(self.source / "demo.rpm", (100, 100))
        second = b.pack(self.source, self.raw(), self.root / "two.tar")
        self.assertEqual(first, second)
        with self.assertRaisesRegex(ValueError, "descriptor digest"):
            cas.import_bundle(self.root / "cas", self.root / "one.tar", raw, first, b.REFERENCE)
        self.assertFalse((self.root / "cas").exists())

    def test_base_key_uri_is_exact_and_only_for_key(self):
        data = manifest.parse(self.raw())
        for entry in data["files"]:
            original = entry["source"]
            entry["source"] = "file:///other" if entry["kind"] == "key" else rpm.KEY.as_uri()
            with self.subTest(entry=entry["name"]), self.assertRaises(ValueError):
                manifest.validate(data)
            entry["source"] = original

    def test_different_signer(self):
        self.report["packages"][0]["signer_key_ids"] = ["00000000"]
        with self.assertRaisesRegex(ValueError, "signer"):
            self.raw()

    def test_unverified_report(self):
        self.report["native_package_signatures_verified"] = False
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.raw()

    def test_altered_metadata_and_rpm(self):
        for name in ("repomd.xml", "mirror.list", "primary.xml.gz", "demo.rpm"):
            path = self.source / name
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "bytes mismatch"):
                self.raw()
            path.write_bytes(original)

    def test_self_provided_key_never_becomes_trusted(self):
        with patch.object(rpm, "command") as command, self.assertRaisesRegex(ValueError, "bundled key"):
            b.native_check(self.source, manifest.parse(self.raw()), self.root)
        command.assert_not_called()

    def test_cold_native_checks_use_pristine_key_and_reject_wrong_header(self):
        data = manifest.parse(self.raw())
        with patch.object(rpm, "KEY_SHA256", cas.sha256((self.source / rpm.KEY.name).read_bytes())), \
                patch.object(rpm, "command") as command, patch.object(rpm, "check_rpm", return_value=["d832c631"]), \
                self.assertRaisesRegex(ValueError, "header mismatch"):
            command.return_value.stdout = "other\t0\t2\t1\tx86_64\n"
            b.native_check(self.source, data, self.root)
        self.assertEqual(command.call_args_list[1].args[0][-2:], ["--import", str(rpm.KEY)])

    def test_unexpected_network_interface(self):
        with patch("os.listdir", return_value=["eth0", "lo"]), patch("os.geteuid", return_value=1000), \
                self.assertRaisesRegex(ValueError, "isolation"):
            b.main("verify")


if __name__ == "__main__":
    unittest.main()
