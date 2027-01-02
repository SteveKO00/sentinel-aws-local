"""Local OS bundle CAS prototype: verified transport, not native signature trust.

Only flat, uncompressed POSIX USTAR regular-file members are supported.
The caller supplies an independently reviewed transport descriptor digest.
No network, package installation, publication, or lock generation.
Linux; store/parent must be controlled by the invoking user, not shared with
untrusted same-UID writers. Every use snapshots and revalidates cached bytes.
"""
import argparse
import hashlib
import json
import os
import shutil
import stat
import tarfile
import tempfile
from contextlib import contextmanager
from pathlib import Path

from os_package_manifest import (canonical, check_directory, digest, fields, hash_file, parse,
                                 require, validate, verify)

MAX_ARCHIVE = 512 * 1024 * 1024
MAX_JSON = 2 * 1024 * 1024
MAX_FILES = 512
BLOCK = 512
CHUNK = 1024 * 1024


@contextmanager
def regular_reader(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "not a regular file")
        yield stream


def read_small(path):
    with regular_reader(path) as stream:
        raw = stream.read(MAX_JSON + 1)
    require(len(raw) <= MAX_JSON, "JSON size limit exceeded")
    return raw


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def pack(source, raw, path):
    data = parse(raw)
    validate(data)
    check_directory(source, data["files"])
    require(len(data["files"]) <= MAX_FILES and
            sum(e["size"] for e in data["files"]) <= MAX_ARCHIVE, "bundle size limit")
    with tarfile.open(path, "x", format=tarfile.USTAR_FORMAT) as archive:
        for entry in data["files"]:
            member = tarfile.TarInfo(entry["name"])
            member.size, member.mode = entry["size"], 0o400
            with regular_reader(source / member.name) as stream:
                archive.addfile(member, stream)
    size, digest = hash_file(path)
    return canonical({"schema": 1, "format": "ustar", "family": data["family"], "platform": data["platform"],
                      "base_reference": data["base_reference"], "manifest_sha256": sha256(raw),
                      "archive_size": size, "archive_sha256": digest})


def reviewed_inputs(manifest_raw, descriptor_raw, expected_descriptor):
    require(len(manifest_raw) <= MAX_JSON and len(descriptor_raw) <= MAX_JSON,
            "JSON size limit exceeded")
    require(digest(expected_descriptor), "reviewed descriptor digest required")
    require(sha256(descriptor_raw) == expected_descriptor, "descriptor digest mismatch")
    desc = parse(descriptor_raw)
    fields(desc, "schema format family platform base_reference manifest_sha256 archive_sha256 archive_size",
           "transport descriptor")
    require(type(desc["schema"]) is int and desc["schema"] == 1 and desc["format"] == "ustar",
            "unsupported transport schema or format")
    require(digest(desc["archive_sha256"]) and digest(desc["manifest_sha256"]),
            "invalid transport digest")
    size = desc["archive_size"]
    require(type(size) is int and 2 * BLOCK <= size <= MAX_ARCHIVE and size % BLOCK == 0,
            "archive size limit or alignment")
    require(sha256(manifest_raw) == desc["manifest_sha256"], "manifest digest mismatch")
    manifest = parse(manifest_raw)
    validate(manifest)
    for key in ("family", "platform", "base_reference"):
        require(desc[key] == manifest[key], "descriptor identity mismatch")
    entries = manifest["files"]
    require(len(entries) <= MAX_FILES, "member count limit exceeded")
    require(all(len(e["name"].encode("ascii")) <= 100 for e in entries), "USTAR filename too long")
    minimum = sum(BLOCK + ((e["size"] + BLOCK - 1) // BLOCK) * BLOCK for e in entries) + 2 * BLOCK
    require(minimum <= size <= MAX_ARCHIVE, "declared members exceed archive budget")
    return desc, manifest


def private_dir(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and not info.st_mode & 0o077, "CAS directories must be private real directories")
    require(path.absolute() == path.resolve(), "CAS path contains symlink or traversal")


def layout(root):
    # Parent must already exist; never create a hierarchy through untrusted parents.
    private_dir(root)
    objects = root / "objects"
    private_dir(objects)
    objects = objects / "sha256"
    private_dir(objects)
    staging = root / "staging"
    private_dir(staging)
    return objects, staging


def snapshot(source, destination, desc):
    """Bounded copy from a regular file; verify the private snapshot before parsing."""
    expected = desc["archive_size"]
    h = hashlib.sha256()
    total = 0
    with regular_reader(source) as src:
        require(os.fstat(src.fileno()).st_size == expected, "archive size mismatch")
        with destination.open("xb") as out:
            while True:
                data = src.read(min(CHUNK, expected - total + 1))
                if not data:
                    break
                total += len(data)
                require(total <= expected, "archive size mismatch")
                out.write(data)
                h.update(data)
            require(total == expected, "archive size mismatch")
            require(h.hexdigest() == desc["archive_sha256"], "archive digest mismatch")
            os.fchmod(out.fileno(), 0o400)
            out.flush()
            os.fsync(out.fileno())


def read_exact(stream, length):
    data = stream.read(length)
    require(len(data) == length, "truncated archive")
    return data


def extract_verified(snapshot_path, target, manifest):
    """Parse bounded USTAR headers, never call tar extract/extractall.

    Reject extensions before TarInfo parsing, enforce reviewed sizes and names
    before writing, and never apply archived modes, owners or timestamps.
    """
    target.mkdir(mode=0o700)
    expected = {e["name"]: e for e in manifest["files"]}
    seen = set()
    zero = b"\0" * BLOCK
    with regular_reader(snapshot_path) as src:
        while True:
            header = read_exact(src, BLOCK)
            if header == zero:
                require(read_exact(src, BLOCK) == zero, "invalid archive end marker")
                for tail in iter(lambda: src.read(CHUNK), b""):
                    require(not any(tail), "unexpected trailing archive content")
                break
            require(header[257:265] == b"ustar\x0000", "unsupported archive header")
            require(header[156:157] in (b"0", b"\0"), "unsupported archive member type")
            require(not any(header[157:257]) and not any(header[345:500]),
                    "links or prefixed names are not allowed")
            try:
                member = tarfile.TarInfo.frombuf(header, "ascii", "strict")
            except (tarfile.HeaderError, UnicodeError, ValueError) as exc:
                raise ValueError("invalid archive header") from exc
            name = member.name
            require(name in expected and name not in seen, "unexpected or duplicate archive member")
            entry = expected[name]
            require(member.size == entry["size"], "archive member size mismatch")
            seen.add(name)
            h = hashlib.sha256()
            remaining = member.size
            with (target / name).open("xb") as out:
                while remaining:
                    chunk = read_exact(src, min(CHUNK, remaining))
                    out.write(chunk)
                    h.update(chunk)
                    remaining -= len(chunk)
                require(h.hexdigest() == entry["sha256"], "archive member digest mismatch")
                os.fchmod(out.fileno(), 0o400)
            padding = (-member.size) % BLOCK
            require(not any(read_exact(src, padding)), "nonzero archive padding")
    require(seen == set(expected), "missing archive members")


def verified_stage(source, work, manifest_raw, desc, manifest):
    archive = work / "archive"
    snapshot(source, archive, desc)
    bundle = work / "bundle"
    extract_verified(archive, bundle, manifest)
    evidence = verify(manifest_raw, bundle, desc["manifest_sha256"])
    return archive, bundle, evidence


def import_bundle(root, source, manifest_raw, descriptor_raw, expected_descriptor):
    desc, manifest = reviewed_inputs(manifest_raw, descriptor_raw, expected_descriptor)
    objects, staging = layout(root)
    destination = objects / desc["archive_sha256"]
    with tempfile.TemporaryDirectory(prefix="import-", dir=staging) as tmp:
        work = Path(tmp)
        archive, _, evidence = verified_stage(source, work, manifest_raw, desc, manifest)
        try:
            # No replacement: existing content must validate or fail closed.
            os.link(archive, destination, follow_symlinks=False)
        except FileExistsError:
            snapshot(destination, work / "existing", desc)
        fd = os.open(objects, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return {**evidence, "archive_sha256": desc["archive_sha256"],
            "object": str(destination), "transport_verified": True}


def materialize(root, manifest_raw, descriptor_raw, expected_descriptor):
    desc, manifest = reviewed_inputs(manifest_raw, descriptor_raw, expected_descriptor)
    objects, staging = layout(root)
    work = Path(tempfile.mkdtemp(prefix=desc["manifest_sha256"] + "-", dir=staging))
    try:
        archive, bundle, evidence = verified_stage(
            objects / desc["archive_sha256"], work, manifest_raw, desc, manifest)
        archive.unlink()
        return {**evidence, "archive_sha256": desc["archive_sha256"],
                "bundle": str(bundle), "transport_verified": True}
    except BaseException:
        shutil.rmtree(work)
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("import", "verify"))
    p.add_argument("--store", required=True, type=Path)
    p.add_argument("--manifest", required=True, type=Path)
    p.add_argument("--descriptor", required=True, type=Path)
    p.add_argument("--expected-descriptor-sha256", required=True)
    p.add_argument("--archive", type=Path, help="explicit local archive for import only")
    a = p.parse_args()
    if (a.action == "import") != (a.archive is not None):
        p.error("--archive is required for import and forbidden for verify")
    raw, desc = read_small(a.manifest), read_small(a.descriptor)
    if a.action == "import":
        result = import_bundle(a.store, a.archive, raw, desc, a.expected_descriptor_sha256)
    else:
        result = materialize(a.store, raw, desc, a.expected_descriptor_sha256)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
