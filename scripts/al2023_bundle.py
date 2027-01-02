"""Build and cold-check a disposable AL2023 CAS candidate. No install or approval."""
import json
import os
import sys
import tarfile
from pathlib import Path

import al2023_acquisition as rpm
import os_package_cas as cas
import os_package_manifest as manifest
from os_package_manifest import canonical, parse, require

# Independent comparison from M0 and M1.4a artifacts and a separate CDN fetch.
# This is an experiment constraint, never a runtime lock or permission to install.
REFERENCE = "70c7119c709993f1d4b582e26c59bde4a5fbb61aaa64c5238d86d640079b197e"
METADATA = ["mirror.list", "repomd.xml", "primary.xml.gz"]


def installed():
    return rpm.inventory(rpm.command(["rpm", "-qa", "--qf", rpm.QF]).stdout)


def candidate(report, observation, before, source):
    require(report["status"] == "verified_acquisition_only"
            and report["native_package_signatures_verified"] is True
            and report["repository_package_checksums_verified"] is True
            and report["installed_inventory_unchanged"] is True
            and report["approved_lock"] is False and report["transaction_replayed"] is False,
            "incomplete acquisition")
    require(report["base_reference"] == observation["base_reference"] == rpm.BASE
            and report["releasever"] == observation["releasever"] == rpm.RELEASE
            and report["vendor_key_sha256"] == rpm.KEY_SHA256, "acquisition identity mismatch")
    install = [p["identity"] for p in report["packages"]]
    rpm.compare_transaction(install, report["remove"], observation)
    require(install == report["install"], "reported installation set mismatch")
    after = [p for p in before if p not in report["remove"]] + install
    root = report["repository_root"]["source"]
    primary = rpm.metadata_record((source / "repomd.xml").read_bytes(), "primary")
    files = [
        {"kind": "metadata", "name": "mirror.list", "source": rpm.MIRRORS},
        {"kind": "metadata", "name": "repomd.xml", "source": rpm.allowed_url(root)},
        {"kind": "metadata", "name": "primary.xml.gz",
         "source": rpm.allowed_url(report["selected_baseurl"] + primary["location"])},
        {"kind": "key", "name": rpm.KEY.name, "source": rpm.KEY.as_uri()},
    ]
    for p in report["packages"]:
        require(p["signer_key_ids"] == ["d832c631"], "unexpected acquisition signer")
        files.append({"kind": "package", "name": p["name"], "identity": p["identity"],
                      "source": rpm.package_url(p["source"], p["sha256"]), "signer_key": rpm.KEY.name})
    spec = {"schema": 1, "family": "al2023", "platform": "linux/amd64", "base_reference": rpm.BASE,
            "repository": {"release": rpm.RELEASE, "allowed_hosts": ["cdn.amazonlinux.com"],
                           "metadata": METADATA, "keys": [rpm.KEY.name]},
            "before": before, "after": sorted(after, key=rpm.key),
            "files": sorted(files, key=lambda e: e["name"])}
    raw = manifest.generate(spec, source)
    actual = {e["name"]: (e["size"], e["sha256"]) for e in parse(raw)["files"]}
    records = report["packages"] + report["metadata"] + [
        dict(report["mirrorlist"], name="mirror.list"), dict(report["repository_root"], name="repomd.xml")]
    for record in records:
        require(actual[record["name"]] == (record["size"], record["sha256"]), "acquisition bytes mismatch")
    require(actual["primary.xml.gz"] == (primary["size"], primary["sha256"]), "primary checksum mismatch")
    return raw


def pack(source, raw, path):
    data = parse(raw)
    manifest.validate(data)
    require(len(data["files"]) <= cas.MAX_FILES and
            sum(e["size"] for e in data["files"]) <= cas.MAX_ARCHIVE, "bundle size limit")
    with tarfile.open(path, "x", format=tarfile.USTAR_FORMAT) as archive:
        for entry in data["files"]:
            member = tarfile.TarInfo(entry["name"])
            member.size, member.mode = entry["size"], 0o400
            with cas.regular_reader(source / member.name) as stream:
                archive.addfile(member, stream)
    size, digest = manifest.hash_file(path)
    return canonical({"schema": 1, "format": "ustar", "family": "al2023", "platform": "linux/amd64",
                      "base_reference": rpm.BASE, "manifest_sha256": cas.sha256(raw),
                      "archive_size": size, "archive_sha256": digest})


def prepare(work, observation, before):
    source = work / "packages"
    with (source / rpm.KEY.name).open("xb") as out:
        out.write(rpm.KEY.read_bytes())
    report = parse(cas.read_small(work / "evidence/acquisition.json"))
    raw = candidate(report, observation, before, source)
    archive = work / "bundle.tar"
    descriptor = pack(source, raw, archive)
    cold = work / "cold"
    cold.mkdir(mode=0o700)
    cas.import_bundle(cold / "cas", archive, raw, descriptor, REFERENCE)
    (cold / "manifest.json").write_bytes(raw)
    (cold / "descriptor.json").write_bytes(descriptor)


def native_check(bundle, data, work):
    require(cas.sha256((bundle / rpm.KEY.name).read_bytes()) == rpm.KEY_SHA256,
            "bundled key differs from pristine key")
    primary = rpm.metadata_record((bundle / "repomd.xml").read_bytes(), "primary")
    require(manifest.hash_file(bundle / "primary.xml.gz") == (primary["size"], primary["sha256"]),
            "primary metadata mismatch")
    trust = work / "keydb"
    trust.mkdir(mode=0o700)
    rpm.command(["rpm", "--dbpath", str(trust), "--initdb"])
    # The archive never supplies the trust anchor.
    rpm.command(["rpmkeys", "--dbpath", str(trust), "--import", str(rpm.KEY)])
    packages = [e for e in data["files"] if e["kind"] == "package"]
    for entry in packages:
        path = bundle / entry["name"]
        require(rpm.check_rpm(path, trust) == ["d832c631"], "unexpected native signer")
        result = rpm.command(["rpm", "--dbpath", str(trust), "-qp", "--qf", rpm.QF, str(path)])
        require(rpm.inventory(result.stdout) == [entry["identity"]], "cold RPM header mismatch")
    controls = rpm.native_negative_controls(bundle / packages[0]["name"], trust, work)
    return len(packages), controls


def cold_check(work, observation, before):
    raw = cas.read_small(work / "manifest.json")
    descriptor = cas.read_small(work / "descriptor.json")
    stage = cas.materialize(work / "cas", raw, descriptor, REFERENCE)
    data, desc = parse(raw), parse(descriptor)
    require(before == data["before"], "cold base mismatch")
    rpm.compare_transaction([p for p in data["after"] if p not in before],
                            [p for p in before if p not in data["after"]], observation)
    count, controls = native_check(Path(stage["bundle"]), data, work)
    require(installed() == before, "cold verification changed inventory")
    return {"status": "verified_disposable_candidate", "descriptor_sha256": REFERENCE, **desc,
            "files": stage["files"], "native_verified_rpms": count, "negative_controls": controls,
            "installed_inventory_unchanged": True, "transport_verified": stage["transport_verified"],
            "approved_lock": False, "transaction_replayed": False,
            "repository_metadata_signature_verified": False, "durable_storage": False}


def main(mode):
    os.umask(0o077)
    require(os.geteuid() != 0 and os.uname().machine == "x86_64", "unsupported execution context")
    require(os.listdir("/sys/class/net") == ["lo"], "network isolation required")
    require(cas.sha256(rpm.KEY.read_bytes()) == rpm.KEY_SHA256, "pristine key mismatch")
    observation = parse(cas.read_small(Path("/observation.json")))
    before = installed()
    require(rpm.sha256(rpm.canonical(before)) == observation["before_sha256"], "base inventory mismatch")
    work = Path("/work")
    if mode == "prepare":
        prepare(work, observation, before)
    else:
        require(mode == "verify", "invalid mode")
        report = cold_check(work, observation, before)
        (work / "bundle-evidence.json").write_bytes(canonical(report))
        print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1])
