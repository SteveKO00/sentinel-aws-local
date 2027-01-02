"""M1.4: collect AL2023 RPM candidates without installing or approving a lock.

Run only in the digest-pinned, disposable AL2023 container. The vendor key
comes from that pristine base, never the candidate bundle. Only public HTTPS
CDN data is fetched; no AWS credentials/APIs, publication or runtime mutation.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

BASE = "public.ecr.aws/amazonlinux/amazonlinux:2023@sha256:9e9af0f7601231ecd771b27e649d6a6e857f3b527d269950c648cc5eaf4cfa1f"
RELEASE = "2023.12.20261219"
KEY = Path("/etc/pki/rpm-gpg/RPM-GPG-KEY-amazon-linux-2023")
KEY_SHA256 = "664b632018bd84f9b249be7bd26937c560edb2f2bfc0cbc01ec5a7b4e06aad56"
MIRRORS = "https://cdn.amazonlinux.com/al2023/core/mirrors/" + RELEASE + "/x86_64/mirror.list"
QF = r"%{NAME}\t%{EPOCHNUM}\t%{VERSION}\t%{RELEASE}\t%{ARCH}\n"
MAX_FILE = 128 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024
ENV = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C", "HOME": "/tmp"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def identity(name, epoch, version, release, arch):
    require(all(isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_+.~-]+", v)
                for v in (name, version, release, arch)), "invalid RPM identity")
    require(str(epoch).isdigit() and arch in {"x86_64", "noarch", "(none)"},
            "invalid RPM epoch/architecture")
    return {"name": name, "epoch": int(epoch), "version": version,
            "release": release, "arch": arch}


def package_identity(pkg):
    return identity(pkg.name, pkg.epoch, pkg.version, pkg.release, pkg.arch)


def key(item):
    return (item["name"], item["epoch"], item["version"], item["release"], item["arch"])


def inventory(text):
    result = []
    for line in text.splitlines():
        values = line.split("\t")
        require(len(values) == 5, "invalid RPM inventory row")
        if values[0] != "gpg-pubkey":
            result.append(identity(*values))
    require(result and len({key(p) for p in result}) == len(result), "empty/duplicate inventory")
    return sorted(result, key=key)


def command(argv, check=True):
    return subprocess.run(argv, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=120, env=ENV, check=check)


def allowed_url(url):
    require(isinstance(url, str) and re.fullmatch(r"[A-Za-z0-9/:._+~-]+", url), "unsafe CDN URL")
    p = urlsplit(url)
    require(p.scheme == "https" and p.netloc == "cdn.amazonlinux.com"
            and not p.query and not p.fragment, "unapproved CDN URL")
    # Vendor repodata uses this exact relative layout for content-addressed RPMs.
    # Canonicalize only that grammar, never arbitrary traversal or encoded paths.
    legacy = re.fullmatch(r"/al2023/core/guids/[a-f0-9]{64}/x86_64/(?:\.\./){4}"
                          r"blobstore/([a-f0-9]{64}/[A-Za-z0-9][A-Za-z0-9._+~-]*\.rpm)", p.path)
    if legacy:
        url = "https://cdn.amazonlinux.com/al2023/blobstore/" + legacy[1]
        p = urlsplit(url)
    require(all(part not in {".", ".."} for part in p.path.split("/")), "unapproved CDN path")
    require(p.path.startswith("/al2023/core/") or re.fullmatch(
        r"/al2023/blobstore/[a-f0-9]{64}/[A-Za-z0-9][A-Za-z0-9._+~-]*\.rpm", p.path),
        "unapproved CDN path")
    return url


def package_url(url, expected_sha):
    require(re.fullmatch(r"[a-f0-9]{64}", expected_sha), "invalid package checksum")
    url = allowed_url(url)
    require(urlsplit(url).path.startswith("/al2023/blobstore/" + expected_sha + "/"),
            "blobstore identity differs from repository checksum")
    return url


class CDNRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = allowed_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, path, limit, expected_size=None, expected_sha=None):
    """Bounded TLS fetch; validate redirects, preserve original bytes, never overwrite."""
    url = allowed_url(url)
    require(0 < limit <= MAX_FILE, "download limit")
    if expected_size is not None:
        require(type(expected_size) is int and 0 < expected_size <= limit, "invalid download size")
    if expected_sha is not None:
        require(re.fullmatch(r"[a-f0-9]{64}", expected_sha), "invalid expected digest")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), CDNRedirect())
    temporary = path.with_name(path.name + ".partial")
    require(not path.exists() and not path.is_symlink(), "download destination exists")
    created = False
    count = 0
    h = hashlib.sha256()
    try:
        with opener.open(url, timeout=30) as response, temporary.open("xb") as out:
            created = True
            allowed_url(response.geturl())
            require(response.status == 200, "unexpected HTTP status")
            require(response.headers.get("Content-Encoding", "identity") == "identity", "encoded response")
            while True:
                data = response.read(min(1024 * 1024, limit - count + 1))
                if not data:
                    break
                count += len(data)
                require(count <= limit, "download exceeds limit")
                out.write(data)
                h.update(data)
        require(count > 0 and (expected_size is None or count == expected_size), "download size mismatch")
        require(expected_sha is None or h.hexdigest() == expected_sha, "download digest mismatch")
        # Same private work directory; exclusive publication, no replacement.
        os.link(temporary, path)
        return {"source": url, "size": count, "sha256": h.hexdigest()}
    finally:
        if created and temporary.exists():
            temporary.unlink()


def metadata_record(root_bytes, kind):
    require(len(root_bytes) <= 4 * 1024 * 1024
            and b"<!DOCTYPE" not in root_bytes.upper() and b"<!ENTITY" not in root_bytes.upper(),
            "unsafe repository metadata XML")
    root = ET.fromstring(root_bytes)
    ns = "{http://linux.duke.edu/metadata/repo}"
    require(root.tag == ns + "repomd", "unexpected repository metadata root")
    records = [d for d in root.findall(ns + "data") if d.get("type") == kind]
    require(len(records) == 1, "missing or duplicate metadata record")
    record = records[0]
    checksum, size, location = (record.find(ns + x) for x in ("checksum", "size", "location"))
    require(checksum is not None and checksum.get("type") == "sha256"
            and re.fullmatch(r"[a-f0-9]{64}", checksum.text or ""), "metadata needs SHA256")
    require(size is not None and (size.text or "").isdigit() and 0 < int(size.text) <= MAX_FILE,
            "invalid metadata size")
    require(location is not None, "missing metadata location")
    href = location.get("href", "")
    require(re.fullmatch(r"repodata/[A-Za-z0-9_.-]+", href), "unsafe metadata location")
    return {"sha256": checksum.text, "size": int(size.text), "location": href}


def signature_result(returncode, text):
    """rpmkeys exit 0 alone may mean unsigned digest-only data; require a signature."""
    require(returncode == 0, "RPM signature command failed")
    require(not re.search(r"NOKEY|NOT OK|BAD|NOTTRUSTED|UNTRUSTED|UNSIGNED", text, re.I),
            "RPM signature rejected")
    signatures = re.findall(r"(?im)^\s*(?:Header )?V[34] (?:RSA|DSA)/SHA(?:256|384|512) "
                            r"Signature, key ID ([0-9a-f]+): OK\s*$", text)
    require(bool(signatures), "RPM has no verified strong signature")
    require(re.search(r"(?im)^\s*(?:Payload )?SHA256 digest: OK\s*$", text),
            "RPM payload SHA256 not verified")
    return sorted(set(s.lower() for s in signatures))


def check_rpm(path, keydb):
    result = command(["rpmkeys", "--dbpath", str(keydb), "--checksig", "--verbose", str(path)], False)
    return signature_result(result.returncode, result.stdout)


def compare_transaction(install, remove, observation):
    # M0 observations constrain this experiment; they are not an artifact hash lock.
    require({key(p) for p in install} == {key(p) for p in observation["install"]},
            "resolved install set differs from M0")
    require({key(p) for p in remove} == {key(p) for p in observation["remove"]},
            "resolved removal set differs from M0")
    require(len(install) == len(observation["install"]) and len(remove) == len(observation["remove"]),
            "duplicate transaction member")
    require(all(p["name"] not in {"gpg-pubkey", "aws-emulator"} for p in install), "non-OS RPM selected")


def native_negative_controls(sample, keydb, work):
    empty = work / "empty-keydb"
    empty.mkdir()
    command(["rpm", "--dbpath", str(empty), "--initdb"])
    unknown = command(["rpmkeys", "--dbpath", str(empty), "--checksig", "--verbose", str(sample)], False)
    require(unknown.returncode != 0 and "NOKEY" in unknown.stdout, "unknown-key rejection not proven")
    changed = work / "tampered.rpm"
    shutil.copyfile(sample, changed)
    with changed.open("r+b") as f:
        f.seek(-1, os.SEEK_END)
        last = f.read(1)
        f.seek(-1, os.SEEK_END)
        f.write(bytes([last[0] ^ 1]))
    bad = command(["rpmkeys", "--dbpath", str(keydb), "--checksig", "--verbose", str(changed)], False)
    require(bad.returncode != 0 and re.search(r"(?im)^.*digest.*(?:BAD|NOT OK)", bad.stdout),
            "native payload-digest rejection not proven")
    changed.unlink()
    return {"untrusted_key": "NOKEY_rejected", "tampered_payload": "native_digest_rejected"}


def collect(observation, work, evidence):
    import dnf
    import hawkey

    for env_key in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        os.environ.pop(env_key, None)

    def checkpoint(stage, **extra):
        evidence.write_text(json.dumps({"scope": "unapproved_al2023_rpm_acquisition",
                                        "stage": stage, "status": "in_progress",
                                        "approved_lock": False, **extra}, sort_keys=True) + "\n")

    checkpoint("preflight")
    require(os.environ.get("SENTINEL_OS_ACQUISITION") == "1", "explicit acquisition opt-in required")
    require(os.uname().machine == "x86_64", "unsupported architecture")
    require(observation["releasever"] == RELEASE and observation["base_reference"] == BASE,
            "observation base/release mismatch")
    require(sha256(KEY.read_bytes()) == KEY_SHA256, "pristine vendor key mismatch")
    before = inventory(command(["rpm", "-qa", "--qf", QF]).stdout)
    require(sha256(canonical(before)) == observation["before_sha256"], "base RPM inventory mismatch")
    require(command(["rpm", "-q", "--qf", "%{VERSION}", "system-release"]).stdout == RELEASE,
            "system-release mismatch")
    require(command(["rpm", "-q", "--qf", "%{VERSION}", "dnf"]).stdout == "4.14.0", "DNF API version drift")
    require(command(["rpm", "-q", "--qf", "%{VERSION}", "rpm"]).stdout == "4.16.1.3", "RPM version drift")
    packages = work / "packages"
    packages.mkdir()
    checkpoint("mirrorlist")
    mirror_record = fetch(MIRRORS, work / "mirror.list", 65536)
    mirrors = [s.strip() for s in (work / "mirror.list").read_text().splitlines()
               if s.strip() and not s.lstrip().startswith("#")]
    require(bool(mirrors), "empty mirror list")
    for url in mirrors:
        allowed_url(url)
    baseurl = mirrors[0].rstrip("/") + "/"
    checkpoint("repository_root_metadata")
    root_record = fetch(baseurl + "repodata/repomd.xml", work / "repomd.expected.xml", 4 * 1024 * 1024)
    expected_primary = metadata_record((work / "repomd.expected.xml").read_bytes(), "primary")
    trust = work / "trusted-keydb"
    trust.mkdir()
    command(["rpm", "--dbpath", str(trust), "--initdb"])
    command(["rpmkeys", "--dbpath", str(trust), "--import", str(KEY)])
    report = {"scope": "unapproved_al2023_rpm_acquisition", "base_reference": BASE,
              "releasever": RELEASE, "vendor_key_sha256": KEY_SHA256,
              "key_trust_basis": "digest-pinned pristine base plus M0 key-file hash",
              "mirrorlist": mirror_record, "selected_baseurl": baseurl, "repository_root": root_record,
              "repository_metadata_signature_verified": False, "packages": [],
              "approved_lock": False, "transaction_replayed": False}
    with dnf.Base() as base:
        base.conf.read()
        base.conf.cachedir = str(work / "cache")
        base.conf.persistdir = str(work / "persist")
        base.conf.logdir = str(work / "logs")
        base.conf.substitutions["releasever"] = RELEASE
        base.conf.substitutions["basearch"] = "x86_64"
        base.conf.proxy = ""
        require(base.conf.install_weak_deps, "weak-dependency selection drift")
        # Explicit sole official repository; never load other configured sources.
        repo = base.repos.add_new_repo("amazonlinux", base.conf, baseurl=[baseurl],
                                      gpgcheck=True, sslverify=True, skip_if_unavailable=False,
                                      gpgkey=["file://" + str(KEY)])
        checkpoint("load_repository_metadata")
        base.fill_sack(load_system_repo=True)
        checkpoint("resolve_transaction")
        base.install("gnupg2", strict=True)
        require(base.resolve(allow_erasing=True), "empty transaction")
        selected = sorted(base.transaction.install_set, key=lambda p: key(package_identity(p)))
        installs = [package_identity(p) for p in selected]
        removes = sorted([package_identity(p) for p in base.transaction.remove_set], key=key)
        compare_transaction(installs, removes, observation)
        report["install"], report["remove"] = installs, removes
        total = 0
        for pkg in selected:
            require(pkg.reponame == "amazonlinux", "unexpected package repository")
            checksum = pkg.chksum
            require(checksum and checksum[0] == hawkey.CHKSUM_SHA256, "non-SHA256 repository checksum")
            expected_sha = bytes(checksum[1]).hex()
            url = package_url(pkg.remote_location(schemes=("https",)), expected_sha)
            name = Path(urlsplit(url).path).name
            require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+~-]*\.rpm", name), "unsafe RPM filename")
            total += int(pkg.downloadsize)
            require(total <= MAX_TOTAL, "package acquisition budget exceeded")
            checkpoint("download_and_verify_rpm", package=name, verified_count=len(report["packages"]))
            path = packages / name
            record = fetch(url, path, MAX_FILE, int(pkg.downloadsize), expected_sha)
            record["signer_key_ids"] = check_rpm(path, trust)
            header = inventory(command(["rpm", "--dbpath", str(trust), "-qp", "--qf", QF, str(path)]).stdout)
            require(header == [package_identity(pkg)], "RPM header differs from repository NEVRA")
            record.update(name=name, identity=header[0], license=pkg.license, sourcerpm=pkg.sourcerpm)
            report["packages"].append(record)
        primary = repo.get_metadata_path("primary")
        require(primary and Path(primary).is_file(), "missing primary repository metadata")
        metadata = list((work / "cache").rglob("repomd.xml"))
        require(len(metadata) == 1, "missing or ambiguous repository root metadata")
        require(sha256(metadata[0].read_bytes()) == root_record["sha256"], "repository root changed")
        require(Path(primary).stat().st_size == expected_primary["size"]
                and sha256(Path(primary).read_bytes()) == expected_primary["sha256"],
                "cached primary differs from repository root checksum")
        report["metadata"] = []
        for path in [metadata[0], Path(primary)]:
            require(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_FILE,
                    "unexpected metadata file")
            report["metadata"].append({"name": path.name, "size": path.stat().st_size,
                                        "sha256": sha256(path.read_bytes())})
        # Retain only these three pinned metadata files alongside RPMs in private
        # scratch for the offline candidate experiment. Never upload this directory.
        for source, name in ((work / "mirror.list", "mirror.list"),
                             (metadata[0], "repomd.xml"), (Path(primary), "primary.xml.gz")):
            with source.open("rb") as src, (packages / name).open("xb") as dst:
                shutil.copyfileobj(src, dst)
        checkpoint("native_negative_controls", verified_count=len(report["packages"]))
        report["negative_controls"] = native_negative_controls(packages / report["packages"][0]["name"], trust, work)
    after = inventory(command(["rpm", "-qa", "--qf", QF]).stdout)
    require(after == before, "acquisition changed installed OS inventory")
    report.update(status="verified_acquisition_only", installed_inventory_unchanged=True, native_package_signatures_verified=True,
                  repository_package_checksums_verified=True, downloaded_bytes=total)
    evidence.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"scope": report["scope"], "packages": len(report["packages"]),
                      "negative_controls": report["negative_controls"], "installed_inventory_unchanged": True,
                      "approved_lock": False, "transaction_replayed": False}, sort_keys=True))


def main():
    observation_path, work_path, report_path = map(Path, sys.argv[1:])
    # The wrapper creates an empty private work dir and passes no runtime mounts.
    try:
        collect(json.loads(observation_path.read_text()), work_path, report_path)
    except Exception as exc:
        previous = json.loads(report_path.read_text()) if report_path.exists() else {}
        previous.update(scope="unapproved_al2023_rpm_acquisition", status="failed",
                        error_type=type(exc).__name__, approved_lock=False)
        if type(exc) is ValueError:
            previous["reason"] = str(exc)
        report_path.write_text(json.dumps(previous, sort_keys=True) + "\n")
        detail = str(exc) if type(exc) is ValueError else "see sanitized stage and failure type"
        raise SystemExit(type(exc).__name__ + ": " + detail) from None


if __name__ == "__main__":
    main()
