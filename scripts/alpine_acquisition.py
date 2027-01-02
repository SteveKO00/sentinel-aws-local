"""M1.4b observed Alpine upgrades. No installation, approval or publication."""
import gzip
import io
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zlib
from pathlib import Path

from os_package_manifest import FAMILIES, canonical, hash_file, parse, require

HERE = Path(__file__).resolve().parent
SOURCES = {
    "alpine-python": ("https://cdn.alpinelinux.org/v3.25", "3.0.12-r0", 8),
    "alpine-terraform": ("https://dl-cdn.alpinelinux.org/alpine/v3.24", "3.0.9-r0", 10),
}
LIMIT = 16 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("unexpected Alpine redirect")


def fetch(folder, base, repo, name, size=None):
    require(base in {v[0] for v in SOURCES.values()} and repo in ("main", "community"),
            "unexpected Alpine repository")
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]*\.apk", name) or name == "APKINDEX.tar.gz",
            "invalid Alpine filename")
    limit = LIMIT if size is None else size
    require(type(limit) is int and 0 < limit <= LIMIT, "invalid Alpine download size")
    url = f"{base}/{repo}/x86_64/{name}"
    path = folder / (repo + ".tar.gz" if size is None else name)
    with urllib.request.build_opener(NoRedirect()).open(url, timeout=45) as response:
        require(response.status == 200 and response.geturl() == url
                and response.headers.get("Content-Encoding", "identity") == "identity",
                "unexpected CDN response")
        content = response.read(limit + 1)
    require(0 < len(content) <= limit and (size is None or len(content) == size), "Alpine size mismatch")
    with path.open("xb") as out:
        out.write(content)
    length, sha = hash_file(path)
    return {"source": url, "name": path.name, "size": length, "sha256": sha}


def native(base, folder, mode, version, root, sample=""):
    cmd = ["docker", "run", "--rm", "--pull=never", "--platform", "linux/amd64",
           "--network", "none", "--read-only", "--user", f"{os.getuid()}:{os.getgid()}",
           "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
           "--pids-limit", "64", "--memory", "512m", "--cpus", "2",
           "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=64m",
           "-v", f"{folder}:/input:ro", "-v", f"{HERE}/verify-alpine-inputs.sh:/verify.sh:ro",
           "--entrypoint", "/bin/sh", base, "/verify.sh", mode, version, root, sample]
    result = subprocess.run(cmd, capture_output=True, timeout=120)
    require(result.returncode == 0, "native Alpine verification failed at " + mode)
    return result.stdout.decode()


def index_text(path):
    # Called only after native verification. Decompress with a fixed bound.
    with gzip.open(path, "rb") as stream:
        raw = stream.read(2 * LIMIT + 1)
    require(len(raw) <= 2 * LIMIT, "Alpine index too large")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        members = [m for m in archive if m.name == "APKINDEX"]
        require(len(members) == 1 and members[0].isreg(), "missing or ambiguous index")
        return archive.extractfile(members[0]).read().decode()


def records(text):
    for block in text.strip().split("\n\n"):
        fields = {}
        for line in block.splitlines():
            label, sep, value = line.partition(":")
            if sep and label in ("C", "P", "V", "A", "S"):
                require(label not in fields, "duplicate identity field")
                fields[label] = value
        require(set(fields) == set("CPVAS"), "incomplete APK record")
        yield fields


def select(observed, installed, indexes):
    names = {p["name"] for p in observed}
    require(len(names) == len(observed), "duplicate observation")
    current = [r for r in records(installed) if r["P"] in names]
    require(len(current) == len(names) and
            {(r["P"], r["V"], r["A"]) for r in current}
            == {(p["name"], p["previous"], "x86_64") for p in observed}, "base version drift")
    selected = {}
    for repo, text in indexes.items():
        for row in records(text):
            name = row["P"]
            if name in names:
                require(name not in selected, "ambiguous APK selection")
                selected[name] = (repo, row)
    require(set(selected) == names, "missing observed APK")
    for p in observed:
        row = selected[p["name"]][1]
        require(row["V"] == p["version"] and row["A"] == "x86_64"
                and row["C"] == p["index_identity"] and row["S"].isdigit(), "signed index drift")
    return selected


def corrupt_payload(content):
    # APK v2 has three gzip streams. Keep signature/control intact and change
    # payload bytes with a valid gzip trailer to test the native integrity check.
    remaining = content
    for i in range(3):
        decoder = zlib.decompressobj(31)
        raw = decoder.decompress(remaining, LIMIT + 1)
        require(decoder.eof and 0 < len(raw) <= LIMIT, "invalid APK v2 stream")
        if i < 2:
            remaining = decoder.unused_data
    require(not decoder.unused_data, "unexpected trailing APK stream")
    data = bytearray(raw)
    data[len(data) // 2] ^= 1
    return content[:-len(remaining)] + gzip.compress(data, mtime=0)


def compare_headers(output, expected):
    seen = set()
    for block in output.split("FILE:")[1:]:
        name, text = block.split("\n", 1)
        require(name in expected and name not in seen and list(records(text)) == [expected[name]],
                "native APK identity mismatch")
        seen.add(name)
    require(seen == set(expected), "missing native APK")


def collect(family, folder):
    root, version, count = SOURCES[family]
    _, base, release = FAMILIES[family]
    observed = parse((HERE / "alpine-observed-upgrades.json").read_bytes())["families"][family]
    require(len(observed) == count and root.endswith("/v" + release), "family mismatch")
    subprocess.run(["docker", "pull", "--platform", "linux/amd64", base], check=True, timeout=300)
    metadata = [fetch(folder, root, repo, "APKINDEX.tar.gz") for repo in ("main", "community")]
    installed = native(base, folder, "indexes", version, root)
    indexes = {repo: index_text(folder / (repo + ".tar.gz")) for repo in ("main", "community")}
    selection = select(observed, installed, indexes)
    headers = {p["name"]: p["header_arch"] for p in observed}
    packages, expected = [], {}
    for name, (repo, row) in sorted(selection.items()):
        filename = f"{name}-{row['V']}.apk"
        # .PKGINFO and the architecture of a published repository index are
        # independent observations. Only busybox-binsh has a noarch header.
        require(headers[name] == ("noarch" if name == "busybox-binsh" else "x86_64"),
                "unsupported header architecture")
        expected[filename] = dict(row, A=headers[name])
        result = fetch(folder, root, repo, filename, int(row["S"]))
        packages.append(dict(result, identity={"name": name, "version": row["V"], "arch": row["A"]},
                             header_arch=headers[name], index_identity=row["C"]))
    sample = packages[0]["name"]
    (folder / "changed.bin").write_bytes(corrupt_payload((folder / sample).read_bytes()))
    compare_headers(native(base, folder, "packages", version, root, sample), expected)
    return {"family": family, "platform": "linux/amd64", "base_reference": base, "apk_version": version,
            "metadata": metadata, "packages": packages, "installed_inventory_unchanged": True,
            "native_package_signatures_verified": True, "native_index_signatures_verified": True,
            "negative_controls": {"untrusted_indexes": True, "untrusted_package": True,
                                  "tampered_payload": "v2 package integrity error"},
            "status": "verified_observed_upgrades_only", "approved_lock": False, "transaction_replayed": False}


if __name__ == "__main__":
    os.umask(0o077)
    family, output = sys.argv[1:]
    with tempfile.TemporaryDirectory() as scratch:
        evidence = collect(family, Path(scratch))
    with Path(output).open("xb") as out:
        out.write(canonical(evidence))
    print(f"{family}: verified {len(evidence['packages'])} observed APKs and both signed indexes")
