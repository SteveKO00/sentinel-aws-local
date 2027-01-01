"""Phase 0 only: observe installed OS packages, not an approved input lock.

Run disposable, networkless, read-only inspection containers from the exact
scanned image IDs. Never mount the checkout or runtime credentials.
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SERVICES = {
    "ingestion-api": "services/ingestion-api/Dockerfile",
    "evidence-worker": "services/evidence-worker/Dockerfile",
    "integration": "tests/integration/Dockerfile",
    "bootstrap": "tests/integration/Dockerfile",
    "terraform": "infra/terraform/environments/local/Dockerfile.combined",
    "aws-emulator": "infra/emulator/Dockerfile",
}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
BASE = re.compile(r"^FROM (\S+@sha256:[0-9a-f]{64})(?: AS \S+)?$", re.M)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def command(args):
    return subprocess.check_output(args, text=True, timeout=180).strip()


def inspect(image, field):
    return command(["docker", "image", "inspect", "--format", field, image])


def read_image(image, script):
    return command(["docker", "run", "--rm", "--network", "none", "--read-only",
                    "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                    "--user", "0:0", "--entrypoint", "/bin/sh", image, "-ec", script])


def apk_packages(raw):
    result = []
    for record in re.split(r"\n\s*\n", raw.strip()):
        fields = {}
        for line in record.splitlines():
            if line[:2] in ("P:", "V:", "A:", "o:", "C:"):
                fields[line[0]] = line[2:]
        require(all(fields.get(k) for k in ("P", "V", "A")), "incomplete APK record")
        result.append({"name": fields["P"], "version": fields["V"], "arch": fields["A"],
                       "origin": fields.get("o", ""), "db_checksum": fields.get("C", "")})
    require(bool(result), "empty APK inventory")
    return sorted(result, key=lambda p: (p["name"], p["arch"], p["version"]))


def rpm_packages(raw):
    result = []
    for line in raw.splitlines():
        fields = line.split("\t")
        require(len(fields) == 5 and all(fields), "incomplete RPM record")
        name, epoch, version, release, arch = fields
        require(epoch.isdigit(), "invalid RPM epoch")
        result.append({"name": name, "epoch": int(epoch), "version": version,
                       "release": release, "arch": arch})
    require(bool(result), "empty RPM inventory")
    return sorted(result, key=lambda p: (p["name"], p["arch"], p["epoch"],
                                         p["version"], p["release"]))


def public_url(value):
    # Do not copy URL credentials, query strings, or fragments to CI evidence.
    # AL2023 repository templates can contain variables; retain safe templates.
    parts = urlsplit(value)
    if (parts.scheme in ("https", "http", "file") and not parts.username
            and not parts.password and not parts.query and not parts.fragment
            and re.fullmatch(r"[A-Za-z0-9_.$/{}/:+%-]+", value)):
        return value
    return "[redacted or unsupported]"


def repository_fields(raw):
    fields = []
    for line in raw.splitlines():
        line = line.strip()
        if line.startswith("[") and re.fullmatch(r"\[[A-Za-z0-9_.-]+\]", line):
            fields.append(line)
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if sep and key in {"baseurl", "mirrorlist", "metalink", "gpgkey"}:
            fields.append(key + "=" + " ".join(public_url(v) for v in value.split()))
        elif sep and key in {"enabled", "gpgcheck", "repo_gpgcheck", "localpkg_gpgcheck",
                              "sslverify", "install_weak_deps"}:
            fields.append(key + "=" + (value if value.lower() in
                          {"0", "1", "yes", "no", "true", "false"} else "[redacted]"))
    return fields


def image_inventory(image, family):
    os_release = read_image(image, "cat /etc/os-release")
    require(re.search(r"^ID=\"?" + ("alpine" if family == "apk" else "amzn")
                      + r"\"?$", os_release, re.M), "unexpected OS family")
    if family == "apk":
        packages = apk_packages(read_image(image, "cat /lib/apk/db/installed"))
        repos = read_image(image, "cat /etc/apk/repositories")
        settings = [public_url(line.split()[-1]) for line in repos.splitlines()
                    if line.strip() and not line.lstrip().startswith("#")]
        metadata = {"repositories": settings,
                    "repository_config_sha256": hashlib.sha256(repos.encode()).hexdigest(),
                    "package_manager": read_image(image, "apk --version"),
                    "trusted_key_file_hashes": read_image(
                        image, 'for f in /etc/apk/keys/*; do test -f "$f" && sha256sum "$f"; done')}
    else:
        packages = rpm_packages(read_image(
            image, r"rpm -qa --qf '%{NAME}\t%{EPOCHNUM}\t%{VERSION}\t%{RELEASE}\t%{ARCH}\n'"))
        paths = read_image(image, 'for f in /etc/yum.repos.d/*.repo /etc/dnf/dnf.conf; '
                                  'do if test -f "$f"; then printf "%s\\n" "$f"; fi; done')
        configs = {}
        for path in paths.splitlines():
            require(re.fullmatch(r"/etc/(yum\.repos\.d/[A-Za-z0-9_.-]+\.repo|dnf/dnf\.conf)",
                                 path), "unexpected repository config path")
            raw = read_image(image, "cat " + path)
            configs[path] = {"normalized_text_sha256": hashlib.sha256(raw.encode()).hexdigest(),
                             "settings": repository_fields(raw)}
        require(bool(configs), "missing RPM repository configuration")
        metadata = {"repository_configs": configs,
                    "system_release_provides": read_image(image, "rpm -q --provides system-release"),
                    "releasever_override": read_image(
                        image, 'for f in /etc/dnf/vars/releasever /etc/yum/vars/releasever; '
                               'do if test -f "$f"; then cat "$f"; fi; done'),
                    "trusted_key_file_hashes": read_image(
                        image, 'for f in /etc/pki/rpm-gpg/*; do if test -f "$f"; '
                               'then sha256sum "$f"; fi; done'),
                    "package_manager": [p for p in packages if p["name"] in
                                        {"dnf", "dnf-data", "libdnf", "rpm"}]}
    require(bool(metadata["trusted_key_file_hashes"]), "missing public key file evidence")
    return {"image_id": inspect(image, "{{.Id}}"),
            "platform": inspect(image, "{{.Os}}/{{.Architecture}}"),
            "os_release": os_release, "family": family, "packages": packages,
            "repository_evidence": metadata}


def package_key(p, family, scanner=False):
    if scanner:
        name, version = p["Name"], p["Version"]
        epoch, release = int(p.get("Epoch") or 0), p.get("Release") or ""
    else:
        name, version = p["name"], p["version"]
        epoch, release = p.get("epoch", 0), p.get("release", "")
    if family == "rpm":
        # Some scanner schemas include epoch/release inside Version.
        if ":" in version:
            prefix, version = version.split(":", 1)
            require(prefix.isdigit() and epoch in (0, int(prefix)), "conflicting epoch")
            epoch = int(prefix)
        if not release and "-" in version:
            version, release = version.rsplit("-", 1)
        return (name, epoch, version, release)
    return (name, version)


def compare_scan(native, report):
    family = native["family"]
    expected_type = "alpine" if family == "apk" else "amazon"
    results = [r for r in report.get("Results", [])
               if r.get("Class") == "os-pkgs" and r.get("Type") == expected_type]
    require(len(results) == 1 and results[0].get("Packages"), "missing scanner OS inventory")
    # rpm's imported public keys are not OS software packages.
    expected = {package_key(p, family) for p in native["packages"] if p["name"] != "gpg-pubkey"}
    observed = {package_key(p, family, True) for p in results[0]["Packages"]
                if p["Name"] != "gpg-pubkey"}
    return {"native_count": len(expected), "scanner_count": len(observed),
            "missing_from_scanner": sorted(expected - observed),
            "extra_in_scanner": sorted(observed - expected),
            "matches": bool(expected) and expected == observed}


def delta(before, after):
    def identities(items):
        return {tuple(sorted(p.items())) for p in items}
    old, new = identities(before["packages"]), identities(after["packages"])
    return {"removed_or_replaced": [dict(p) for p in sorted(old - new)],
            "added_or_replaced": [dict(p) for p in sorted(new - old)]}


def main(evidence):
    bases = {}
    failures = []
    summary = {"kind": "observed-baseline-not-approved-lock",
               "commit": command(["git", "rev-parse", "HEAD"]), "services": {}}
    for service, dockerfile in SERVICES.items():
        try:
            image = (evidence / f"{service}.image-id.txt").read_text().strip()
            require(DIGEST.fullmatch(image), "invalid scanned image ID")
            base = BASE.search((ROOT / dockerfile).read_text())
            require(base is not None, "missing pinned Dockerfile base")
            ref = base[1]
            family = "rpm" if service == "aws-emulator" else "apk"
            if ref not in bases:
                # Pull only the public, digest-pinned base; inspection runs offline.
                command(["docker", "pull", "--platform", "linux/amd64", ref])
                base_inventory = image_inventory(ref, family)
                base_inventory["reference"] = ref
                require(base_inventory["platform"] == "linux/amd64", "unsupported base platform")
                bases[ref] = base_inventory
                (evidence / ("os-base-" + base_inventory["image_id"][7:] + ".json")).write_text(
                    json.dumps(base_inventory, indent=2, sort_keys=True) + "\n")
            base_inventory = bases[ref]
            native = image_inventory(image, family)
            require(native["image_id"] == image and native["platform"] == "linux/amd64",
                    "wrong runtime image or platform")
            base_layers = json.loads(inspect(ref, "{{json .RootFS.Layers}}"))
            runtime_layers = json.loads(inspect(image, "{{json .RootFS.Layers}}"))
            require(bool(base_layers) and runtime_layers[:len(base_layers)] == base_layers,
                    "runtime does not contain pinned base layers")
            scan = json.loads((evidence / f"{service}.scan.json").read_text())
            native["base_reference"] = ref
            native["base_image_id"] = base_inventory["image_id"]
            native["base_layers_match"] = True
            native["package_delta"] = delta(base_inventory, native)
            native["trivy_comparison"] = compare_scan(native, scan)
            (evidence / f"{service}.os-inventory.json").write_text(
                json.dumps(native, indent=2, sort_keys=True) + "\n")
            comparison = native["trivy_comparison"]
            summary["services"][service] = {"image_id": image, "base_reference": ref, **comparison}
            print(f"{service}: native {comparison['native_count']}, scanner "
                  f"{comparison['scanner_count']}, match={comparison['matches']}")
            if not comparison["matches"]:
                failures.append(service + ": OS scanner inventory mismatch")
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            # No exception output from repository/config commands enters artifacts.
            failures.append(service + ": " + type(exc).__name__)
            print(f"{service}: inventory collection failed ({type(exc).__name__})")
    summary["failures"] = failures
    (evidence / "os-package-baseline.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n")
    require(not failures and len(summary["services"]) == len(SERVICES),
            "OS package baseline incomplete; inspect evidence")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
