"""Verify reviewed manifest digest and bundle bytes only; no signature/solver claim."""
import argparse
import json
from pathlib import Path
from os_package_manifest import verify

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("bundle", type=Path)
    p.add_argument("--expected-sha256", required=True,
                   help="digest from an independently reviewed, committed reference")
    args = p.parse_args()
    print(json.dumps(verify(args.manifest.read_bytes(), args.bundle, args.expected_sha256), sort_keys=True))

if __name__ == "__main__":
    main()
