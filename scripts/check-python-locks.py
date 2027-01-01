"""Validate strict hash locks, including inherited runtime pins."""
import re
from pathlib import Path

SERVICES = ("services/ingestion-api", "services/evidence-worker")
PIN = re.compile(r"([A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*)==([0-9]+(?:\.[0-9]+)*(?:\.post[0-9]+)?)((?: --hash=sha256:[a-f0-9]{64})+)")
HASH = re.compile(r"--hash=sha256:([a-f0-9]{64})")


def read_lock(path, base=None, build=False):
    lines = path.read_text(encoding="utf-8").splitlines()
    pins = dict(base or {})
    if base is not None:
        if lines[:1] != ["-r requirements.lock"]:
            raise ValueError(f"{path}: missing runtime lock")
        lines = lines[1:]
    if not lines:
        raise ValueError(f"{path}: empty lock")
    for line in lines:
        match = PIN.fullmatch(line)
        if not match:
            raise ValueError(f"{path}: exact version and SHA-256 required")
        name = re.sub(r"[-_.]+", "-", match[1]).lower()
        hashes = HASH.findall(match[3])
        if len(hashes) != len(set(hashes)) or name in pins or ((name in {"pip", "setuptools"}) != build):
            raise ValueError(f"{path}: duplicate or unexpected package/hash {name}")
        pins[name] = (match[2], frozenset(hashes))
    if build and set(pins) != {"pip", "setuptools"}:
        raise ValueError("Build lock inventory mismatch")
    return pins


def check(root):
    builds = []
    for directory in (*SERVICES, "tests/integration"):
        runtime = read_lock(root / directory / "requirements.lock")
        print(f"{directory}: {len(runtime)} hash-locked runtime pins")
        builds.append(read_lock(root / directory / "requirements-build.lock", build=True))
        if directory in SERVICES:
            dev = read_lock(root / directory / "requirements-dev.lock", runtime)
            print(f"{directory}: {len(dev)} hash-locked pins with test tools")
    if not all(b == builds[0] for b in builds):
        raise ValueError("Build locks diverged")


if __name__ == "__main__":
    check(Path(__file__).resolve().parents[1])
