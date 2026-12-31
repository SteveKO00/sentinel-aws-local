"""Fail closed on missing, additional or mismatched disposable Worker outcomes."""
import json
import sys

GROUPS = {
    "configuration_verified": (
        "CreateKeys",
        "ConfigureBuckets",
        "ConfigureTables",
        "CreateRole",
        "RoleDenyPolicy",
    ),
    "identity_verified": (
        "AssumeRole",
        "ExplicitDenySessionIdentity",
        "RoleDenyIdentity",
    ),
    "verified": (
        "ProvisionerS3Control",
        "ProvisionerDDBControl",
        "WorkerPutObject",
        "WorkerHeadObject",
        "WorkerGetObject",
        "WorkerReserve",
        "WorkerReadPending",
        "WorkerComplete",
        "WorkerReadCompleted",
        "ProvisionerKMSAdminControl",
        "DenyKMSAdminState",
        "DenyKMSAdminExplicitState",
        "DenyKMSAdminRoleState",
    ),
    "authorization_rejected": (
        "DenyOutsidePrefixPut",
        "DenyOutsidePrefixGet",
        "DenyOtherBucketGet",
        "DenyDeleteObject",
        "DenyOtherTableGet",
        "DenyDeleteItem",
        "DenyDirectEvidenceGenerateDataKey",
        "DenyDirectIndexGenerateDataKey",
        "DenyDirectEvidenceDecrypt",
        "DenyDirectIndexDecrypt",
        "DenyUnrelatedKeyGenerateDataKey",
        "DenyKMSAdmin",
        "DenyKMSAdminExplicit",
        "DenyRoleGetObject",
        "DenyKMSAdminRole",
    ),
}
EXPECTED = {name: status for status, names in GROUPS.items() for name in names}


def accepted(report):
    if report.get("scope") != "disposable_worker_role_kms":
        return False
    results = report["results"]
    if results.keys() != EXPECTED.keys():
        return False
    for name, status in EXPECTED.items():
        entry = results[name]
        if entry.get("status") != status:
            return False
        if name.endswith("State") and (entry.get("before"), entry.get("after")) != ("Enabled", "Enabled"):
            return False
    return True


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as stream:
        if not accepted(json.load(stream)):
            sys.exit("Worker authorization or control failed. Inspect worker-role-kms.json")
