"""Explicit update path only. Compare independent M0 / M1.4b evidence to local files.

Requires the original GitHub ZIPs, a private directory of downloaded files and
the pinned local base image. Never invoked by CI, restore or runtime builds.
"""
import argparse
import io
import os
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import alpine_acquisition as apk
import os_package_cas as cas
import os_package_manifest as m
from os_package_manifest import canonical, parse, require

# Digests of the independently read GitHub evidence ZIPs, not package hashes.
BASELINE = "1a1d314deccb4b46551c05ffb148d3944e2c5d98503f25e66318a6d7568438c5"
SERVICES = {"alpine-python": "ingestion-api", "alpine-terraform": "terraform"}
REPORTS = {
    "alpine-python": "3a616ca2de0f846732701fb77ad99733899f72da5a4cf635087407180222f469",
    "alpine-terraform": "71af7c3ee745b0c06aca3a0e0d6b42914bd7596dca0754247ba1ce1d53da8bdd",
}


def evidence(path, expected, *names):
    raw = cas.read_small(path)
    require(cas.sha256(raw) == expected, "historical evidence digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return [parse(z.read(name)) for name in names]


def inventory(data):
    return [{k: item[k] for k in ("name", "version", "arch")} for item in data["packages"]]


def generate(family, baseline, report, source, destination):
    service, reference = SERVICES[family], REPORTS[family]
    _, base, release = m.FAMILIES[family]
    root, version, count = apk.SOURCES[family]
    initial, final = evidence(baseline, BASELINE, "os-base-" + base.split(":")[-1] + ".json",
                              service + ".os-inventory.json")
    [observed] = evidence(report, reference, family + ".json")
    require(initial["reference"] == final["base_reference"] == observed["base_reference"] == base
            and observed["family"] == family and len(observed["packages"]) == count
            and observed["native_index_signatures_verified"] is True
            and observed["native_package_signatures_verified"] is True, "historical evidence mismatch")
    records = [dict(e, kind="metadata") for e in observed["metadata"]]
    records += [dict(e, kind="package", signer_key=m.ALPINE_KEY_FILE) for e in observed["packages"]]
    with tempfile.TemporaryDirectory() as tmp:
        signer = apk.native(base, Path(tmp), "signer", version, root).encode()
    origin = "/etc/apk/keys/" + m.ALPINE_SIGNER
    require(cas.sha256(signer) + "  " + origin in
            initial["repository_evidence"]["trusted_key_file_hashes"].splitlines(), "base signer mismatch")
    records.append(dict(kind="key", name=m.ALPINE_KEY_FILE, source="file://" + origin,
                        size=len(signer), sha256=cas.sha256(signer)))
    data = dict(schema=2, family=family, platform="linux/amd64", base_reference=base,
                repository=dict(release=release, allowed_hosts=[urlsplit(root).hostname],
                                metadata=["main.tar.gz", "community.tar.gz"], keys=[m.ALPINE_KEY_FILE]),
                before=inventory(initial), after=inventory(final), files=sorted(records, key=lambda e: e["name"]))
    m.validate(data)
    raw = canonical(data)
    # Only generated control JSON survives. The source directory stays unchanged.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        bundle = work / "files"
        bundle.mkdir()
        m.check_directory(source, [e for e in records if e["kind"] != "key"])
        for e in records:
            if e["kind"] == "key":
                (bundle / e["name"]).write_bytes(signer)
            else:
                cas.snapshot(source / e["name"], bundle / e["name"],
                             {"archive_size": e["size"], "archive_sha256": e["sha256"]})
        descriptor = cas.pack(bundle, raw, work / "bundle.tar")
        cas.reviewed_inputs(raw, descriptor, cas.sha256(descriptor))
    destination.mkdir(mode=0o700, parents=True)
    for name, content in (("manifest.json", raw), ("descriptor.json", descriptor)):
        with (destination / name).open("xb") as out:
            out.write(content)
    print(f"UNAPPROVED {family} descriptor SHA-256 {cas.sha256(descriptor)}")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family", choices=REPORTS)
    for option in ("baseline", "report", "source", "destination"):
        parser.add_argument(option, type=Path)
    generate(**vars(parser.parse_args()))
