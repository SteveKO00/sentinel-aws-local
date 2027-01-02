"""Prepare, restore and verify unapproved Alpine candidates. Only prepare uses the CDN."""
import argparse
import os
import shutil
import tempfile
from pathlib import Path

import alpine_acquisition as apk
import os_package_cas as cas
import os_package_manifest as m
from os_package_manifest import canonical, parse, require

CANDIDATES = apk.HERE.parent / "locks/os/candidates"
# Precomputed from M0, M1.4b and a separate acquisition. Never derive these
# comparison values from a newly supplied archive or its descriptor.
REFERENCES = {
    "alpine-python": "c6e675b576df90ebf6f26c93b3542f8dc7f56937da76ffb0a03d279dcf6ad071",
    "alpine-terraform": "fd1d69b80932a56095f92ef3665b2b245cb1952fd1cafcf1669fa79b4e2e99f9",
}


def controls(family):
    directory = CANDIDATES / family
    raw = cas.read_small(directory / "manifest.json")
    descriptor = cas.read_small(directory / "descriptor.json")
    inputs = (raw, descriptor, REFERENCES[family])
    desc, data = cas.reviewed_inputs(*inputs)
    require(data["family"] == family and data["schema"] == 2, "candidate family mismatch")
    return inputs, desc, data


def verify_inventory(data, installed):
    before = [{"name": r["P"], "version": r["V"], "arch": r["A"]} for r in apk.records(installed)]
    require(sorted(before, key=lambda p: p["name"]) == data["before"], "pristine inventory mismatch")
    observed = parse(cas.read_small(apk.HERE / "alpine-observed-upgrades.json"))["families"][data["family"]]
    changes = {p["name"]: p for p in observed}
    require(len(changes) == len(observed) == apk.SOURCES[data["family"]][2], "upgrade count mismatch")
    expected = [dict(p, version=changes[p["name"]]["version"]) if p["name"] in changes else p
                for p in data["before"]]
    require(expected == data["after"], "unexpected inventory change")
    return observed


def verify_native(folder, data):
    root, version, _ = apk.SOURCES[data["family"]]
    base = data["base_reference"]
    # The trusted key always comes from the pristine image. The bundled copy
    # is evidence only. Both native invocations use --network none, --pull=never.
    signer = apk.native(base, folder, "signer", version, root).encode()
    require(signer == (folder / m.ALPINE_KEY_FILE).read_bytes(), "bundled signer mismatch")
    installed = apk.native(base, folder, "indexes", version, root)
    observed = verify_inventory(data, installed)
    indexes = {repo: apk.index_text(folder / (repo + ".tar.gz")) for repo in ("main", "community")}
    selected = apk.select(observed, installed, indexes)
    headers = {p["name"]: p["header_arch"] for p in observed}
    expected = {}
    for entry in data["files"]:
        if entry["kind"] != "package":
            continue
        ident = entry["identity"]
        name = ident["name"]
        repo, row = selected[name]
        require(entry["source"] == f"{root}/{repo}/x86_64/{entry['name']}"
                and entry["index_identity"] == row["C"] and entry["size"] == int(row["S"])
                and entry["header_arch"] == headers[name] and ident["version"] == row["V"]
                and ident["arch"] == row["A"], "signed APK index mismatch")
        expected[entry["name"]] = dict(row, A=headers[name])
    require(len(expected) == len(observed), "incomplete APK set")
    sample = sorted(expected)[0]
    with (folder / "changed.bin").open("xb") as out:
        out.write(apk.corrupt_payload((folder / sample).read_bytes()))
    apk.compare_headers(apk.native(base, folder, "packages", version, root, sample), expected)
    return len(expected)


def check_store(store, inputs, data):
    stage = cas.materialize(store, *inputs)
    folder = Path(stage["bundle"])
    try:
        return verify_native(folder, data)
    finally:
        shutil.rmtree(folder.parent)


def backup_object(source, backup, desc):
    # Private copy on the destination filesystem. Publish without overwriting.
    cas.private_dir(backup.parent)
    with tempfile.TemporaryDirectory(dir=backup.parent) as tmp:
        copy = Path(tmp) / "backup"
        cas.snapshot(source, copy, desc)
        require(not source.samefile(copy), "backup shares the primary inode")
        os.link(copy, backup, follow_symlinks=False)
    fd = os.open(backup.parent, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def prepare(family, backup, report):
    inputs, desc, data = controls(family)
    # Nothing except the independent backup and sanitized acquisition report
    # survives this function. Restore has no access to the initial CAS or CDN.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        source = work / "vendor"
        source.mkdir()
        acquisition = apk.collect(family, source)
        with report.open("xb") as out:
            out.write(canonical(acquisition))
        (source / "changed.bin").unlink()
        root, version, _ = apk.SOURCES[family]
        signer = apk.native(data["base_reference"], source, "signer", version, root)
        with (source / m.ALPINE_KEY_FILE).open("xb") as out:
            out.write(signer.encode())
        m.verify(inputs[0], source, desc["manifest_sha256"])
        archive = work / "vendor.tar"
        require(cas.pack(source, inputs[0], archive) == inputs[1], "candidate transport drift")
        primary = work / "primary" / family
        primary.parent.mkdir()
        imported = cas.import_bundle(primary, archive, *inputs)
        check_store(primary, inputs, data)
        backup_object(Path(imported["object"]), backup, desc)
    require(not work.exists(), "primary scratch cleanup failed")


def recover(family, store_root, backup=None):
    inputs, desc, data = controls(family)
    store_root = store_root.absolute()
    store = store_root / family
    if backup is not None:
        require(not store.exists() and not store.is_symlink(), "restore requires a fresh family store")
        cas.private_dir(store_root)
        # Failed imports and native checks must leave no destination behind.
        with tempfile.TemporaryDirectory(dir=store_root) as tmp:
            staged = Path(tmp) / family
            restored = cas.import_bundle(staged, backup, *inputs)
            require(not Path(restored["object"]).samefile(backup), "restore shares the backup inode")
            count = check_store(staged, inputs, data)
            staged.rename(store)
    else:
        require(store.is_dir(), "missing family store")
        count = check_store(store, inputs, data)
    return dict(desc, descriptor_sha256=inputs[2], status="restored" if backup is not None else "verified",
                approved_lock=False, transaction_replayed=False, durable_storage=False,
                native_verified_apks=count, native_verified_indexes=2, transport_verified=True,
                before=len(data["before"]), expected_after=len(data["after"]), members=len(data["files"]),
                installed_inventory_unchanged=True, negative_controls=["untrusted_indexes", "untrusted_apk",
                                                                      "tampered_payload"])


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for mode in ("prepare", "restore", "verify"):
        part = actions.add_parser(mode)
        part.add_argument("family", choices=REFERENCES)
        if mode != "verify":
            part.add_argument("--backup", type=Path, required=True)
        if mode != "prepare":
            part.add_argument("--store-root", type=Path, required=True)
        part.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.family, args.backup, args.report)
        print(f"{args.family}: verified backup copied, temporary primary removed")
    else:
        result = recover(args.family, args.store_root, getattr(args, "backup", None))
        with args.report.open("xb") as out:
            out.write(canonical(result))
        print(canonical(result).decode())


if __name__ == "__main__":
    main()
