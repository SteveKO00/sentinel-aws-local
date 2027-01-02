"""M1 manifest and byte verification. NOT native package signature verification.

An independently reviewed manifest digest is required by the verifier. A
candidate generated from local files is never automatically approved.
"""
import hashlib
import json
import re
import stat
from pathlib import Path
from urllib.parse import urlsplit

# Provenance identifier only. Never open a path supplied by a manifest.
AL2023_BASE_KEY = "RPM-GPG-KEY-amazon-linux-2023"
ALPINE_SIGNER = "alpine-devel@lists.alpinelinux.org-6165ee59.rsa.pub"
ALPINE_KEY_FILE = "6165ee59.pub"
PYTHON_VIRTUAL = {"name": ".python-rundeps", "version": "20261216.025242", "arch": "noarch"}
SHA = re.compile(r"[a-f0-9]{64}")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+~:-]*")
FILENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+~-]*")
FAMILIES = {
    "alpine-python": ("apk", "python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e", "3.25"),
    "alpine-terraform": ("apk", "hashicorp/terraform:1.17.3@sha256:6d6999dfef9c3b8c2e2b34bd13cd8c5f856b17565933d505c62add4893891a0f", "3.24"),
    "al2023": ("rpm", "public.ecr.aws/amazonlinux/amazonlinux:2023@sha256:9e9af0f7601231ecd771b27e649d6a6e857f3b527d269950c648cc5eaf4cfa1f", "2023.12.20261219"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(value, names, label):
    require(isinstance(value, dict) and set(value) == set(names.split()), "invalid " + label + " fields")


def token(value):
    return isinstance(value, str) and TOKEN.fullmatch(value) is not None


def filename(value):
    return isinstance(value, str) and FILENAME.fullmatch(value) is not None


def digest(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def unique_json(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique_json,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid JSON constant")))


def canonical(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode()


def package(identity, family):
    fields(identity, "name version arch" if family == "apk" else "name epoch version release arch", "package identity")
    require(all(token(identity[k]) for k in ("name", "version", "arch")), "invalid package identity")
    require(identity["name"] not in {"gpg-pubkey", "aws-emulator"}, "not an OS package")
    require(identity["arch"] in {"x86_64", "noarch"}, "unsupported package architecture")
    if family == "rpm":
        require(type(identity["epoch"]) is int and identity["epoch"] >= 0 and token(identity["release"]),
                "invalid RPM epoch/release")
    return tuple(sorted(identity.items()))


def inventory(items, family, allow_virtual=False):
    require(isinstance(items, list) and bool(items), "empty or invalid inventory")
    keys = [tuple(sorted(item.items())) if allow_virtual and item == PYTHON_VIRTUAL
            else package(item, family) for item in items]
    require(len(keys) == len(set(keys)), "duplicate inventory identity")
    return set(keys)


def source_host(value):
    require(isinstance(value, str), "invalid source")
    parts = urlsplit(value)
    require(parts.scheme == "https" and parts.hostname and not parts.username and not parts.password
            and not parts.query and not parts.fragment and parts.port in (None, 443),
            "source must be public HTTPS without credentials, query or fragment")
    return parts.hostname


def validate(manifest, candidate=False):
    fields(manifest, "schema family base_reference platform repository before after files", "manifest")
    require(type(manifest["schema"]) is int and manifest["schema"] in (1, 2), "unsupported schema")
    require(isinstance(manifest["family"], str) and manifest["family"] in FAMILIES, "unknown family")
    family, base, release = FAMILIES[manifest["family"]]
    alpine_v2 = manifest["schema"] == 2
    require(not alpine_v2 or family == "apk", "schema 2 requires Alpine")
    require(manifest["base_reference"] == base and manifest["platform"] == "linux/amd64",
            "base or platform mismatch")
    repo = manifest["repository"]
    fields(repo, "release allowed_hosts metadata keys", "repository")
    require(repo["release"] == release, "repository release mismatch")
    hosts = repo["allowed_hosts"]
    require(isinstance(hosts, list) and bool(hosts)
            and all(isinstance(h, str) and re.fullmatch(r"[a-z0-9.-]+", h) for h in hosts)
            and len(hosts) == len(set(hosts)), "invalid source host allowlist")
    if family == "apk":
        require(set(hosts) <= {"cdn.alpinelinux.org", "dl-cdn.alpinelinux.org"}, "unexpected Alpine host")
    else:
        # Additional mirror hosts require explicit reviewed code change.
        require(set(hosts) <= {"cdn.amazonlinux.com"}, "unexpected AL2023 host")
    virtual = alpine_v2 and manifest["family"] == "alpine-python"
    before = inventory(manifest["before"], family, virtual)
    after = inventory(manifest["after"], family, virtual)
    if virtual:
        require(PYTHON_VIRTUAL in manifest["before"] and PYTHON_VIRTUAL in manifest["after"],
                "Python virtual dependency changed")
    if alpine_v2:
        root = ("https://cdn.alpinelinux.org" if manifest["family"] == "alpine-python"
                else "https://dl-cdn.alpinelinux.org/alpine")
        root += "/v" + release
        require(hosts == [urlsplit(root).hostname], "Alpine source family mismatch")
        require(repo["keys"] == [ALPINE_KEY_FILE] and repo["metadata"] == ["main.tar.gz", "community.tar.gz"],
                "Alpine key or index inventory mismatch")
    entries = manifest["files"]
    require(isinstance(entries, list) and bool(entries), "missing files")
    names, kinds, packages = set(), {"metadata": set(), "key": set()}, set()
    for entry in entries:
        require(isinstance(entry, dict), "invalid file entry")
        kind = entry.get("kind")
        require(kind in ("package", "metadata", "key"), "unknown file kind")
        expected = "name kind source" + (" identity signer_key" if kind == "package" else "")
        if alpine_v2 and kind == "package":
            expected += " header_arch index_identity"
        fields(entry, expected + ("" if candidate else " size sha256"), "file")
        name = entry["name"]
        require(filename(name) and name not in names, "unsafe or duplicate filename")
        names.add(name)
        base_key = (manifest["family"] == "al2023" and kind == "key"
                    and name == AL2023_BASE_KEY
                    and entry["source"] == "file:///etc/pki/rpm-gpg/" + AL2023_BASE_KEY)
        if alpine_v2 and kind == "key":
            require(name == ALPINE_KEY_FILE and entry["source"] == "file:///etc/apk/keys/" + ALPINE_SIGNER,
                    "invalid Alpine base key provenance")
            base_key = True
        if not base_key:
            require(source_host(entry["source"]) in hosts, "source host not approved")
        if family == "apk":
            require("/v" + release + "/" in urlsplit(entry["source"]).path or kind == "key",
                    "Alpine source branch mismatch")
        if alpine_v2 and kind == "metadata":
            require(entry["source"] == f"{root}/{name.split('.')[0]}/x86_64/APKINDEX.tar.gz",
                    "Alpine index source mismatch")
        if alpine_v2 and kind == "package":
            require(entry["source"] in {f"{root}/{r}/x86_64/{name}" for r in ("main", "community")},
                    "Alpine package source mismatch")
        if not candidate:
            require(type(entry["size"]) is int and entry["size"] > 0 and digest(entry["sha256"]),
                    "invalid file digest or size")
        if kind == "package":
            require(name.endswith("." + family), "package extension mismatch")
            ident = package(entry["identity"], family)
            if alpine_v2:
                item = entry["identity"]
                require(item["arch"] == "x86_64" and name == item["name"] + "-" + item["version"] + ".apk",
                        "Alpine repository identity mismatch")
                architecture = "noarch" if item["name"] == "busybox-binsh" else "x86_64"
                require(entry["header_arch"] == architecture and isinstance(entry["index_identity"], str)
                        and re.fullmatch(r"Q1[A-Za-z0-9+/]{27}=", entry["index_identity"]),
                        "Alpine header or index identity mismatch")
            require(ident not in packages, "duplicate package artifact identity")
            packages.add(ident)
            require(filename(entry["signer_key"]), "invalid signer key reference")
        else:
            kinds[kind].add(name)
    for field, kind in (("metadata", "metadata"), ("keys", "key")):
        value = repo[field]
        require(isinstance(value, list) and bool(value) and all(filename(v) for v in value)
                and len(value) == len(set(value)) and set(value) == kinds[kind],
                "missing or unexpected repository " + field)
    require(all(e["signer_key"] in kinds["key"] for e in entries if e["kind"] == "package"),
            "missing declared signer key")
    # Inventory difference is only a declared transaction closure, not solver proof.
    require(packages == after - before, "artifact identities do not equal declared added/replaced packages")
    require(bool(packages), "empty package transaction")
    return {"added_or_replaced": len(after - before), "removed_or_replaced": len(before - after)}


def check_directory(bundle, entries):
    require(bundle.is_dir() and not bundle.is_symlink(), "bundle must be a real directory")
    expected = {e["name"] for e in entries}
    actual = {p.name for p in bundle.iterdir()}
    require(actual == expected, "missing or unexpected bundle members")
    for name in expected:
        path = bundle / name
        require(stat.S_ISREG(path.lstat().st_mode), "non-regular bundle member")


def hash_file(path):
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
            size += len(chunk)
    return size, h.hexdigest()


def generate(spec, bundle):
    validate(spec, candidate=True)
    check_directory(bundle, spec["files"])
    # Copy before mutation. The source spec and existing locks are never modified.
    result = parse(canonical(spec))
    for entry in result["files"]:
        entry["size"], entry["sha256"] = hash_file(bundle / entry["name"])
    validate(result)
    return canonical(result)


def verify(raw, bundle, expected_digest):
    require(digest(expected_digest), "reviewed manifest SHA-256 is required")
    require(hashlib.sha256(raw).hexdigest() == expected_digest, "manifest digest mismatch")
    manifest = parse(raw)
    delta = validate(manifest)
    check_directory(bundle, manifest["files"])
    for entry in manifest["files"]:
        size, sha = hash_file(bundle / entry["name"])
        require((size, sha) == (entry["size"], entry["sha256"]), "bundle member mismatch: " + entry["name"])
    return {"status": "manifest_and_bytes_verified_only", "family": manifest["family"],
            "files": len(manifest["files"]), "native_signatures_verified": False,
            "transaction_replayed": False, **delta}
