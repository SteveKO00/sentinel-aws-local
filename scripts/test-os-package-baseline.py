"""Unit checks for baseline inventory parsing, scanner comparison and redaction."""
import runpy
import unittest
from pathlib import Path

M = runpy.run_path(str(Path(__file__).with_name("collect-os-package-baseline.py")))


class InventoryTests(unittest.TestCase):
    def test_apk(self):
        packages = M["apk_packages"]("P:busybox\nV:1.2-r0\nA:x86_64\nC:Q1test\n\nP:zlib\nV:1.3-r2\nA:x86_64\n")
        self.assertEqual(len(packages), 2)
        self.assertEqual(packages[0]["db_checksum"], "Q1test")
        with self.assertRaises(ValueError):
            M["apk_packages"]("P:missing-version\nA:x86_64")

    def test_rpm(self):
        p = M["rpm_packages"]("rpm\t0\t4.1\t1.amzn2023\tx86_64\n")
        self.assertEqual(p[0]["release"], "1.amzn2023")
        with self.assertRaises(ValueError):
            M["rpm_packages"]("rpm\tbad\t4.1\t1.amzn2023\tx86_64")

    def test_compare(self):
        native = {"family": "rpm", "packages": [
            {"name": "rpm", "epoch": 0, "version": "4.1", "release": "1.amzn2023", "arch": "x86_64"},
            {"name": "gpg-pubkey", "epoch": 0, "version": "abc", "release": "123", "arch": "(none)"}]}
        report = {"Results": [{"Class": "os-pkgs", "Type": "amazon", "Packages": [
            {"Name": "rpm", "Version": "4.1", "Release": "1.amzn2023"}]}]}
        self.assertTrue(M["compare_scan"](native, report)["matches"])
        report["Results"][0]["Packages"][0]["Version"] = "4.0"
        self.assertFalse(M["compare_scan"](native, report)["matches"])
        with self.assertRaises(ValueError):
            M["compare_scan"](native, {"Results": []})

    def test_url_redaction(self):
        self.assertEqual(M["public_url"]("https://example.org/repo"), "https://example.org/repo")
        for url in ("https://user:secret@example.org/repo", "https://example.org/?token=x"):
            self.assertEqual(M["public_url"](url), "[redacted or unsupported]")


if __name__ == "__main__":
    unittest.main()
