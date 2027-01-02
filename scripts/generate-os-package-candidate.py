"""Generate an unapproved manifest candidate from explicit spec and local bytes."""
import argparse
import hashlib
from pathlib import Path
from os_package_manifest import generate, parse

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec", type=Path)
    p.add_argument("bundle", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    if args.output.resolve().is_relative_to(args.bundle.resolve()):
        p.error("output manifest must be outside the bundle")
    raw = generate(parse(args.spec.read_bytes()), args.bundle)
    with args.output.open("xb") as f:
        f.write(raw)
    print("UNAPPROVED candidate SHA-256:", hashlib.sha256(raw).hexdigest())

if __name__ == "__main__":
    main()
