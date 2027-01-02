"""Alpine parser and acquisition controls. Native verification runs in CI."""
import gzip
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import alpine_acquisition as a

OLD = "C:old\nP:demo\nV:1-r0\nA:x86_64\nS:12\n"
NEW = OLD.replace("old", "new").replace("1-r0", "2-r0")
OBS = [dict(name="demo", previous="1-r0", version="2-r0", index_identity="new")]


class AlpineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_exact_index_and_header(self):
        selected = a.select(OBS, OLD, {"main": NEW})
        a.compare_headers("FILE:demo.apk\n" + NEW, {"demo.apk": selected["demo"][1]})

    def test_missing_ambiguous_and_unexpected_upgrade(self):
        for indexes in ({}, {"main": NEW, "community": NEW}, {"main": OLD},
                        {"main": NEW.replace("x86_64", "noarch")}, {"main": NEW.replace("new", "other")},
                        {"main": NEW+"P:extra\n"}):
            with self.subTest(indexes=indexes), self.assertRaises(ValueError):
                a.select(OBS, OLD, indexes)
        with self.assertRaisesRegex(ValueError, "base version"):
            a.select(OBS, NEW, {"main": NEW})

    def test_native_record_mismatch_and_missing(self):
        valid = "FILE:demo.apk\n" + NEW
        for text in ("", valid + "\n" + valid, valid.replace("demo.apk", "other.apk"),
                     valid.replace("new", "unknown"), valid.replace("S:12", "S:13"),
                     valid.replace("x86_64", "noarch")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                a.compare_headers(text, {"demo.apk": next(a.records(NEW))})

    def test_noarch_header_does_not_change_index(self):
        row = next(a.records(NEW))
        native = "FILE:busybox-binsh.apk\n" + NEW.replace("x86_64", "noarch")
        a.compare_headers(native, {"busybox-binsh.apk": dict(row, A="noarch")})
        self.assertEqual(row["A"], "x86_64")

    def test_invalid_sources_rejected_before_network(self):
        base = a.SOURCES["alpine-python"][0]
        with patch("urllib.request.build_opener") as opener:
            for url, repo, name, size in ((base, "main", "../a.apk", 1), (base, "edge", "a.apk", 1),
                                          (base + ".invalid", "main", "a.apk", 1),
                                          (base, "main", "a.apk", a.LIMIT + 1)):
                with self.assertRaises(ValueError):
                    a.fetch(self.root, url, repo, name, size)
            opener.assert_not_called()
        with self.assertRaisesRegex(ValueError, "redirect"):
            a.NoRedirect().redirect_request(None)

    def test_download_size(self):
        root = a.SOURCES["alpine-terraform"][0]
        with patch("urllib.request.build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status, response.headers = 200, {}
            response.geturl.return_value = root + "/main/x86_64/demo.apk"
            for content in (b"x", b"xyz"):
                response.read.return_value = content
                with self.assertRaisesRegex(ValueError, "size mismatch"):
                    a.fetch(self.root, root, "main", "demo.apk", 2)
        self.assertFalse((self.root / "demo.apk").exists())

    def test_reject_duplicate_index_and_link(self):
        path = self.root / "index"
        for link in (False, True):
            with tarfile.open(path, "w:gz") as t:
                m = tarfile.TarInfo("APKINDEX")
                if link:
                    m.type = tarfile.SYMTYPE
                    t.addfile(m)
                else:
                    m.size = len(NEW)
                    for _ in range(2):
                        t.addfile(m, io.BytesIO(NEW.encode()))
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                a.index_text(path)

    def test_negative_control_preserves_structure(self):
        apk = b"".join(gzip.compress(v) for v in (b"sig", b"header", b"abc"))
        self.assertEqual(gzip.decompress(a.corrupt_payload(apk)), b"sigheaderacc")
        with self.assertRaises(ValueError):
            a.corrupt_payload(apk + b"unexpected")

    def test_container_error_cannot_pass_native_check(self):
        with patch("subprocess.run") as run:
            run.return_value.returncode = 1
            with self.assertRaisesRegex(ValueError, "native Alpine"):
                a.native("image", self.root, "indexes", "version", "repo")
            args = run.call_args.args[0]
            self.assertIn("--read-only", args)
            self.assertEqual(args[args.index("--network") + 1], "none")


if __name__ == "__main__":
    unittest.main()
