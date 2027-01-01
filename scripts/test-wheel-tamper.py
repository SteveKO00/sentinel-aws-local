"""Exercise pip hash rejection on a copy of a verified real wheel."""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

manifest = json.loads(Path(__file__).with_name("python-wheel-provenance.json").read_text())["wheels"]
wheel, = Path(sys.argv[1]).glob("six-*.whl")
digest = manifest[wheel.name]["sha256"]
if hashlib.sha256(wheel.read_bytes()).hexdigest() != digest:
    raise RuntimeError("Original wheel hash mismatch")
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = root / "source"
    source.mkdir()
    copied = source / wheel.name
    shutil.copyfile(wheel, copied)
    lock = root / "requirements.lock"
    lock.write_text(f"six=={wheel.name.split('-')[1]} --hash=sha256:{digest}\n")
    cmd = [sys.executable, "-m", "pip", "download", "--no-cache-dir", "--no-index",
           "--no-deps", "--only-binary=:all:", "--require-hashes",
           "--find-links", str(source), "--dest", str(root / "out"), "-r", str(lock)]
    subprocess.run(cmd, check=True, capture_output=True)
    shutil.rmtree(root / "out")
    with copied.open("ab") as stream:
        stream.write(b"sentinel-tamper-test")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0 or "DO NOT MATCH THE HASHES" not in result.stderr:
        raise RuntimeError("Expected pip hash mismatch rejection")
    print("Clean wheel accepted; tampered wheel rejected by pip require-hashes")
