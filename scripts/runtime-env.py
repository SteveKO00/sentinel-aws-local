import configparser
from pathlib import Path

root = Path(".local")
config = configparser.ConfigParser()
config.read(root / "emulator.credentials")
key = config["default"]["aws_access_key_id"]
secret = config["default"]["aws_secret_access_key"]
if not key.startswith("EMULATOR") or not secret or any(c.isspace() for c in key + secret):
    raise SystemExit("Invalid local emulator credentials")
(root / "provision.env").write_text(
    f"AWS_ACCESS_KEY_ID={key}\nAWS_SECRET_ACCESS_KEY={secret}\nAWS_REGION=us-east-1\n"
    "AWS_DEFAULT_REGION=us-east-1\nAWS_ENDPOINT_URL=https://127.0.0.1:9297\n"
)
