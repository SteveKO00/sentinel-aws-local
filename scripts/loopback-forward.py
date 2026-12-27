"""Local Linux Docker host TCP passthrough; no TLS termination or AWS calls."""

import ipaddress
import os
import select
import signal
import socket
import socketserver
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve()
PID_FILE = HERE.parent.parent / ".local" / "ingress.pid"


class Relay(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, target):
        self.target = target
        self.slots = threading.BoundedSemaphore(32)
        super().__init__(("127.0.0.1", 8080), Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            with socket.create_connection(self.server.target, timeout=5) as upstream:
                client = self.request
                client.settimeout(5)
                peers = {client: upstream, upstream: client}
                while peers:
                    readable, _, _ = select.select(list(peers), [], [], 30)
                    if not readable:
                        return
                    for src in readable:
                        dst = peers[src]
                        chunk = src.recv(16384)
                        if not chunk:
                            del peers[src]
                            dst.shutdown(socket.SHUT_WR)
                        else:
                            dst.sendall(chunk)
        except OSError:
            # Transport failures convey no payload, JWT, certificate or credential logs.
            return


def stop():
    if not PID_FILE.exists():
        return
    pid = int(PID_FILE.read_text().strip())
    if pid <= 1:
        raise SystemExit("Invalid ingress relay PID")
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        if len(cmd) >= 3 and cmd[1] == os.fsencode(HERE):
            os.kill(pid, signal.SIGTERM)
    except (FileNotFoundError, ProcessLookupError):
        pass
    finally:
        PID_FILE.unlink(missing_ok=True)


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Supply the inspected internal bridge IP or --stop")
    if sys.argv[1] == "--stop":
        stop()
        return
    address = ipaddress.IPv4Address(sys.argv[1])
    if not address.is_private or address.is_loopback or address.is_link_local:
        raise SystemExit("Expected a private Docker bridge IPv4 address")
    with Relay((str(address), 8080)) as relay:
        # PID file appears only after local loopback bind succeeded.
        with PID_FILE.open("x") as pid_file:
            pid_file.write(str(os.getpid()))
        print("Loopback TLS passthrough listening on 127.0.0.1:8080", flush=True)
        relay.serve_forever()


if __name__ == "__main__":
    main()
