"""Validate exact Python version locks before invoking pip on the CI runner."""
import re
from pathlib import Path

SERVICES = ("services/ingestion-api", "services/evidence-worker")
PIN = re.compile(r"([A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*)==([0-9]+(?:\.[0-9]+)*(?:\.post[0-9]+)?)")


def read_lock(path, base=None):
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
            raise ValueError(f"{path}: expected an exact version pin")
        name = re.sub(r"[-_.]+", "-", match[1]).lower()
        if name in pins or name in {"pip", "setuptools"}:
            raise ValueError(f"{path}: duplicate or build-only package {name}")
        pins[name] = match[2]
    return pins


def check(root):
    for directory in (*SERVICES, "tests/integration"):
        runtime = read_lock(root / directory / "requirements.lock")
        print(f"{directory}: {len(runtime)} exact runtime pins")
        if directory in SERVICES:
            dev = read_lock(root / directory / "requirements-dev.lock", runtime)
            print(f"{directory}: {len(dev)} exact pins with test tools")


if __name__ == "__main__":
    check(Path(__file__).resolve().parents[1])
