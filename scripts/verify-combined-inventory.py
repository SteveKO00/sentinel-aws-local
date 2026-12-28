"""Require both Go binaries and their main packages in an unfiltered Trivy report."""
import json
import sys
from pathlib import Path


def main():
    report = json.loads(Path(sys.argv[1]).read_text())
    results = [r for r in report["Results"] if r.get("Type") == "gobinary"]
    assert len(results) == 2, "expected exactly two Go binaries"
    expected = {
        "github.com/hashicorp/terraform": ("1.17.3+dirty", "bin/terraform"),
        "github.com/hashicorp/terraform-provider-aws": ("6.22.0", "terraform-provider-aws"),
    }
    for name, (version, target) in expected.items():
        matches = [r for r in results if r["Target"].endswith(target) or
                   (target == "terraform-provider-aws" and target in r["Target"])]
        assert len(matches) == 1, f"missing or duplicated binary: {name}"
        result = matches[0]
        packages = result["Packages"]
        main_package = [p for p in packages if p["Name"] == name]
        assert len(main_package) == 1, f"missing main module: {name}"
        assert main_package[0]["Version"].lstrip("v") == version, f"incorrect version: {name}"
        stdlib = [p for p in packages if p["Name"] == "stdlib"]
        assert len(stdlib) == 1 and stdlib[0]["Version"].lstrip("v") == "1.27.5"
        assert any(p["Name"] == "golang.org/x/net" and p["Version"].lstrip("v") == "0.64.0"
                   for p in packages), f"missing patched x/net: {name}"
        findings = result.get("Vulnerabilities") or []
        print(f"{name} {main_package[0]['Version']}: {len(findings)} HIGH/CRITICAL findings")
    # Trivy's original image-wide exit status remains mandatory in CI.
    assert not any(r.get("Vulnerabilities") for r in report["Results"]), "image findings remain"


if __name__ == "__main__":
    main()
