"""Verify the one reviewed historical finding and exercise the real pinned scanner."""
import json
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "f5f62dec4ae91fa2322107c79ccf1bcc7c58eceb"
SOURCE = "scripts/al2023_acquisition.py"
PUBLIC_DIGEST = "664b632018bd84f9b249be7bd26937c560edb2f2bfc0cbc01ec5a7b4e06aad56"
FINGERPRINT = f"{COMMIT}:{SOURCE}:generic-api-key:22"


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def git(path, *args):
    return subprocess.check_output(["git", *args], cwd=path, text=True).rstrip("\n")


def assignment(value):
    return f'KEY_SHA256 = "{value}"'


def check_policy():
    policy = ROOT / ".gitleaksignore"
    require(not policy.is_symlink() and policy.read_bytes() == (FINGERPRINT + "\n").encode(),
            "Expected only the reviewed Gitleaks fingerprint")
    lines = git(ROOT, "--no-replace-objects", "show", f"{COMMIT}:{SOURCE}").splitlines()
    require(lines[21] == assignment(PUBLIC_DIGEST), "Historical public checksum mismatch")
    return policy


def check_detection(scanner, policy):
    # No test token enters project history, diagnostics or workflow artifacts.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        git(repo, "init", "-q")
        (repo / policy.name).write_bytes(policy.read_bytes())
        path = repo / SOURCE
        path.parent.mkdir()
        expected = set()
        for value in (PUBLIC_DIGEST, secrets.token_hex(32)):
            path.write_text("\n" * 21 + assignment(value) + "\n")
            git(repo, "add", SOURCE)
            git(repo, "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                "commit", "-q", "-m", "Synthetic scanner control")
            expected.add(git(repo, "rev-parse", "HEAD") + f":{SOURCE}:generic-api-key:22")
        report = repo / "redacted.json"
        result = subprocess.run([scanner, "git", "--redact", "--log-opts=--all",
                                 "--report-path", report, "."], cwd=repo, capture_output=True)
        require(result.returncode == 1, "Negative control did not return the leak exit code")
        findings = json.loads(report.read_bytes())
        require(len(findings) == 2 and {f["Fingerprint"] for f in findings} == expected,
                "Scanner must reject both a copied checksum and a different token")


if __name__ == "__main__":
    check_detection(Path(sys.argv[1]).resolve(strict=True), check_policy())
    print("Reviewed source and fingerprint matched. Both synthetic findings blocked.")
