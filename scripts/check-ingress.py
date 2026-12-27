"""Verify the published loopback listener from the GitHub Actions host."""

import http.client
import ssl
import time

HOST = "127.0.0.1"
PORT = 8080
PATH = "/openapi.json"
trusted = ssl.create_default_context(cafile=".local/api.crt")

# Wait for the API to start; never send a JWT without a validated TLS channel.
deadline = time.monotonic() + 60
while True:
    conn = http.client.HTTPSConnection(HOST, PORT, context=trusted, timeout=5)
    try:
        conn.request("GET", PATH)
        with conn.getresponse() as response:
            assert response.status == 200
            response.read()
        break
    except ssl.SSLCertVerificationError:
        raise
    except (OSError, http.client.HTTPException):
        if time.monotonic() >= deadline:
            raise
        time.sleep(1)
    finally:
        conn.close()

conn = http.client.HTTPSConnection(HOST, PORT, context=ssl.create_default_context(), timeout=5)
try:
    conn.request("GET", PATH)
except ssl.SSLCertVerificationError:
    pass
else:
    raise AssertionError("Ingress trusted an unconfigured certificate")
finally:
    conn.close()

conn = http.client.HTTPConnection(HOST, PORT, timeout=5)
try:
    conn.request("GET", PATH)
    conn.getresponse()
except (ConnectionResetError, BrokenPipeError, http.client.RemoteDisconnected):
    pass
else:
    raise AssertionError("Ingress accepted a plaintext HTTP connection")
finally:
    conn.close()

print("Host HTTPS, untrusted certificate rejection and plaintext HTTP rejection passed")
