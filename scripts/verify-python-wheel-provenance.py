"""Cross-check committed wheel allowlist against official PyPI release metadata.

Never generate or modify locks from network responses; fail closed on mismatch.
"""
import json
import re
import runpy
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
read_lock = runpy.run_path(str(ROOT / "scripts/check-python-locks.py"))["read_lock"]


def main():
    pins = set()
    for directory in ("services/ingestion-api", "services/evidence-worker", "tests/integration"):
        root = ROOT / directory
        runtime = read_lock(root / "requirements.lock")
        groups = [runtime, read_lock(root / "requirements-build.lock", build=True)]
        if directory.startswith("services/"):
            groups.append(read_lock(root / "requirements-dev.lock", runtime))
        for group in groups:
            pins.update((name, version, digest) for name, (version, hashes) in group.items() for digest in hashes)
    manifest = json.loads((ROOT / "scripts/python-wheel-provenance.json").read_text())["wheels"]
    records = {(v["name"], v["version"], v["sha256"]) for v in manifest.values()}
    if pins != records:
        raise RuntimeError("Lock and provenance inventory mismatch")
    releases = {}
    for filename, entry in sorted(manifest.items()):
        name, version, digest = (entry[k] for k in ("name", "version", "sha256"))
        if not re.fullmatch(r"[a-z0-9-]+", name) or not re.fullmatch(r"[0-9.]+(?:post[0-9]+)?", version):
            raise RuntimeError("Invalid release metadata path")
        key = (name, version)
        if key not in releases:
            url = f"https://pypi.org/pypi/{name}/{version}/json"
            with urllib.request.urlopen(url, timeout=20) as response:
                if response.geturl() != url:
                    raise RuntimeError("Unexpected release metadata redirect")
                releases[key] = json.load(response)["urls"]
        if not any(x["filename"] == filename and x["packagetype"] == "bdist_wheel"
                   and not x["yanked"] and x["digests"]["sha256"] == digest
                   for x in releases[key]):
            raise RuntimeError(f"PyPI wheel metadata mismatch: {filename}")
        print(f"PyPI SHA256 verified: {filename}")
    print(f"Verified {len(manifest)} wheel files across {len(releases)} releases")


if __name__ == "__main__":
    main()
