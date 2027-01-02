"""Offline guard tests. Mocks do NOT prove native RPM verification or networking."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import al2023_acquisition as a

URL = 'https://cdn.amazonlinux.com/al2023/core/repo/Packages/test.rpm'
GOOD = ('test.rpm:\n    Header V4 RSA/SHA256 Signature, key ID d832c631: OK\n'
        '    Header SHA256 digest: OK\n    Payload SHA256 digest: OK\n    MD5 digest: OK\n')


class Response(io.BytesIO):
    def __init__(self, payload, final=URL, status=200, encoding='identity'):
        super().__init__(payload)
        self.final = final
        self.status = status
        self.headers = {'Content-Encoding': encoding}

    def geturl(self):
        return self.final


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def response(self, payload, **kwargs):
        opener = unittest.mock.Mock()
        opener.open.return_value = Response(payload, **kwargs)
        return patch('urllib.request.build_opener', return_value=opener)

    def test_verified_signature_requires_payload_digest(self):
        self.assertEqual(a.signature_result(0, GOOD), ['d832c631'])
        with self.assertRaisesRegex(ValueError, 'payload SHA256'):
            a.signature_result(0, GOOD.replace('    Payload SHA256 digest: OK\n', ''))

    def test_digest_only_is_not_signature_pass(self):
        with self.assertRaisesRegex(ValueError, 'no verified strong signature'):
            a.signature_result(0, '    Payload SHA256 digest: OK\n    MD5 digest: OK\n')

    def test_native_error_not_arbitrary_rejection(self):
        for code, text in [(1, GOOD), (0, GOOD.replace('key ID d832c631: OK', 'key ID d832c631: NOKEY')),
                           (0, GOOD.replace('digest: OK', 'digest: BAD')),
                           (0, GOOD.replace('RSA/SHA256', 'RSA/SHA1')),
                           (0, 'Permission denied')]:
            with self.subTest(code=code, text=text), self.assertRaises(ValueError):
                a.signature_result(code, text)

    def test_official_url_and_bad_sources(self):
        self.assertEqual(a.allowed_url(URL), URL)
        for url in ['http://cdn.amazonlinux.com/al2023/core/file',
                    'https://cdn.amazonlinux.com.evil.test/al2023/core/file',
                    'https://user:password@cdn.amazonlinux.com/al2023/core/file',
                    URL+'?token=abc', URL+'#frag', URL.replace('test.rpm', '../test.rpm'),
                    URL.replace('test.rpm', '%2e%2e/test.rpm'),
                    URL.replace('test.rpm', 'x\\test.rpm'), URL+'\n', None]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                a.allowed_url(url)

    def test_redirect_rejected_before_follow(self):
        with self.assertRaises(ValueError):
            a.CDNRedirect().redirect_request(None, None, 302, '', {}, 'http://evil.test/x')

    def test_exact_download_and_no_overwrite(self):
        data = b'original package'
        target = self.root/'x.rpm'
        with self.response(data):
            result = a.fetch(URL, target, 100, len(data), a.sha256(data))
        self.assertEqual(target.read_bytes(), data)
        self.assertEqual(result['sha256'], a.sha256(data))
        with self.assertRaisesRegex(ValueError, 'exists'):
            a.fetch(URL, target, 100)

    def test_tamper_size_limit_cleanup(self):
        for payload, cap, size, sha in [(b'bad', 10, 3, a.sha256(b'yes')),
                                         (b'too long', 2, None, None),
                                         (b'', 10, None, None),
                                         (b'bad', 10, 4, None)]:
            target = self.root/'x.rpm'
            with self.subTest(payload=payload), self.response(payload), self.assertRaises(ValueError):
                a.fetch(URL, target, cap, size, sha)
            self.assertFalse(target.exists())
            self.assertFalse(target.with_name('x.rpm.partial').exists())

    def test_http_metadata_and_final_host(self):
        for kwargs in [{'status': 206}, {'encoding': 'gzip'}, {'final': 'https://evil.test/file'}]:
            with self.subTest(kwargs=kwargs), self.response(b'x', **kwargs), self.assertRaises(ValueError):
                a.fetch(URL, self.root/'x.rpm', 10)
            self.assertFalse((self.root/'x.rpm').exists())

    def test_preexisting_partial_is_not_deleted(self):
        partial = self.root/'x.rpm.partial'
        partial.write_bytes(b'do not destroy')
        with self.response(b'package'), self.assertRaises(FileExistsError):
            a.fetch(URL, self.root/'x.rpm', 10)
        self.assertEqual(partial.read_bytes(), b'do not destroy')

    def test_inventory_epoch_and_pseudo_keys(self):
        text = ('gpg-pubkey\t0\td832c631\t123\t(none)\n'
                'shadow-utils\t2\t4.9\t12.amzn2023.0.5\tx86_64\n')
        p, = a.inventory(text)
        self.assertEqual(p['epoch'], 2)
        with self.assertRaises(ValueError):
            a.inventory(text+text)
        with self.assertRaises(ValueError):
            a.inventory('empty')

    def test_exact_transaction_and_removal(self):
        item = a.identity('new', 0, '1.0', '1.amzn2023', 'x86_64')
        old = {**item, 'name':'old'}
        observed = {'install':[item], 'remove':[old]}
        a.compare_transaction([item], [old], observed)
        for installs, removes in [([], [old]), ([item], []), ([item, item], [old]),
                                  ([{**item, 'version':'2.0'}], [old])]:
            with self.subTest(installs=installs), self.assertRaises(ValueError):
                a.compare_transaction(installs, removes, observed)

    def test_repository_metadata_checksum_link(self):
        xml = ('<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="primary">'
               '<checksum type="sha256">' + 'a'*64 + '</checksum><size>12</size>'
               '<location href="repodata/primary.xml.gz"/></data></repomd>').encode()
        self.assertEqual(a.metadata_record(xml, 'primary')['size'], 12)
        for changed in (xml.replace(b'sha256', b'md5'),
                        xml.replace(b'>12<', b'>0<'),
                        xml.replace(b'repodata/primary', b'../primary'),
                        b'<!DOCTYPE repo>' + xml,
                        xml.replace(b'primary', b'other')):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                a.metadata_record(changed, 'primary')

    def test_repository_metadata_duplicate_primary(self):
        data = ('<data type="primary"><checksum type="sha256">' + 'a'*64
                + '</checksum><size>12</size><location href="repodata/p.gz"/></data>')
        xml = ('<repomd xmlns="http://linux.duke.edu/metadata/repo">'
               + data + data + '</repomd>').encode()
        with self.assertRaisesRegex(ValueError, 'duplicate metadata'):
            a.metadata_record(xml, 'primary')

    def test_wrapper_preserves_rootless_isolation_and_dnf_tmpfs(self):
        wrapper = Path(__file__).with_name('check-al2023-acquisition.sh').read_text()
        for mount in ('/tmp:rw,nosuid,nodev,noexec,size=128m',
                      '/var/tmp:rw,nosuid,nodev,noexec,size=128m'):
            self.assertEqual(wrapper.count('--tmpfs ' + mount), 1)
        for flag in ('--read-only', '--cap-drop ALL', '--security-opt no-new-privileges',
                     '--user "$(id -u):$(id -g)"'):
            self.assertIn(flag, wrapper)
        for directory in ('cache', 'persist', 'logs'):
            self.assertIn('"$work/' + directory + '"', wrapper)
        self.assertNotIn('--privileged', wrapper)
        self.assertNotIn('/var/run/docker.sock', wrapper)

    def test_vendor_blobstore_normalization_and_digest_binding(self):
        sha = 'a' * 64
        canonical = 'https://cdn.amazonlinux.com/al2023/blobstore/' + sha + '/p-1.x86_64.rpm'
        legacy = ('https://cdn.amazonlinux.com/al2023/core/guids/' + 'b' * 64
                  + '/x86_64/../../../../blobstore/' + sha + '/p-1.x86_64.rpm')
        self.assertEqual(a.package_url(legacy, sha), canonical)
        self.assertEqual(a.package_url(canonical, sha), canonical)
        with self.assertRaisesRegex(ValueError, 'differs from repository checksum'):
            a.package_url(canonical, 'c' * 64)

    def test_blobstore_rejects_other_traversal_and_sources(self):
        sha = 'a' * 64
        prefix = 'https://cdn.amazonlinux.com/al2023/core/guids/' + 'b' * 64 + '/x86_64/'
        suffix = 'blobstore/' + sha + '/p.rpm'
        for url in (prefix + '../' * 3 + suffix, prefix + '../' * 5 + suffix,
                    prefix + '%2e%2e/' * 4 + suffix,
                    'https://cdn.amazonlinux.com/al2023/' + suffix.replace(sha, 'bad'),
                    'https://cdn.amazonlinux.com.evil.test/al2023/' + suffix,
                    'https://cdn.amazonlinux.com/al2023/' + suffix + '?token=abc'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                a.package_url(url, sha)

    def test_no_emulator_in_transaction(self):
        item = a.identity('aws-emulator', 0, '1.0', '1', 'x86_64')
        with self.assertRaisesRegex(ValueError, 'non-OS RPM'):
            a.compare_transaction([item], [], {'install':[item], 'remove':[]})


if __name__ == '__main__':
    unittest.main(verbosity=2)
