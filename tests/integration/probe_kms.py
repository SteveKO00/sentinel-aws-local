"""P0 KMS capability experiment, only in disposable isolated local CI."""
import json
import os
import re
import secrets

from botocore.exceptions import BotoCoreError, ClientError

from bootstrap import client


def main():
    if os.environ.get("AWS_CA_BUNDLE") != "/runtime/ca.pem":
        raise RuntimeError("Local CA required")
    if client("sts").get_caller_identity()["Account"] != "000000000000":
        raise RuntimeError("Non-local account")
    kms = client("kms")
    results = {}
    key_id = None
    stage = "CreateKey"
    try:
        metadata = kms.create_key(
            Description="Sentinel disposable P0 capability probe",
            KeyUsage="ENCRYPT_DECRYPT",
            KeySpec="SYMMETRIC_DEFAULT",
        )["KeyMetadata"]
        key_id = metadata["KeyId"]
        if not re.fullmatch(r"[A-Za-z0-9-]{1,128}", key_id):
            raise RuntimeError("Unexpected local key ID")
        if metadata["Arn"] != f"arn:aws:kms:us-east-1:000000000000:key/{key_id}":
            raise RuntimeError("Unexpected local key ARN")
        results[stage] = {"status": "api_success"}
        stage = "Encrypt"
        plaintext = secrets.token_bytes(32)
        ciphertext = kms.encrypt(KeyId=key_id, Plaintext=plaintext)["CiphertextBlob"]
        if not ciphertext or ciphertext == plaintext:
            raise RuntimeError("Invalid ciphertext")
        results[stage] = {"status": "api_success"}
        stage = "Decrypt"
        recovered = kms.decrypt(KeyId=key_id, CiphertextBlob=ciphertext)["Plaintext"]
        if recovered != plaintext:
            raise RuntimeError("KMS round trip mismatch")
        results[stage] = {"status": "roundtrip_verified"}
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
        results[stage] = {"status": "api_error", "code": code if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) else "Unknown"}
    except BotoCoreError as exc:
        results[stage] = {"status": "client_error", "type": type(exc).__name__}
    finally:
        for operation in ("CreateKey", "Encrypt", "Decrypt"):
            results.setdefault(operation, {"status": "not_run"})
        # The CI persistence check destroys this disposable emulator and its keys.
        # No key ID, plaintext, ciphertext, or credentials are emitted.
        print(json.dumps({"scope": "disposable_kms_capability", "results": results}, sort_keys=True))


if __name__ == "__main__":
    main()
