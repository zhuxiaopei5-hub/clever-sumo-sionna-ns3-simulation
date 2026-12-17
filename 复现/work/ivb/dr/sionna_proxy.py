#!/usr/bin/env python3
"""Sit between ns-3 and the Sionna server, and replace the server when it crashes or stalls.

Usage: sionna_proxy.py <max-depth> <output-dir> [scene-independent server args...]

Dr.Jit aborts at random on long runs (nanothread queue.cpp:356), and a lost server would cost
hours of simulation. ns-3 only does blocking request/reply over UDP, so the proxy can start a new
server, replay the latest position of every vehicle and repeat the pending request; ns-3 does not
notice. A new server moves vehicles to their latest positions rather than to the ones last applied
(at most the 3 m update threshold apart), so each restart is recorded in restarts.txt.
"""
import os
import select
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

LISTEN_PORT = 8103
SERVER_PORT = 8104
STALL_LIMIT = int(os.environ.get("STALL_LIMIT", "300"))
SETUP_LIMIT = 600
MAX_TRIES_PER_REQUEST = 5


class ServerLost(Exception):
    pass


class Server:
    def __init__(self, depth, out, extra):
        self.depth, self.out, self.extra = depth, Path(out), extra
        self.count = 0
        self.proc = None
        self.sock = None
        self.locations = {}

    def start(self):
        self.count += 1
        self.log = self.out / f"server-{self.count}.log"
        with open(self.log, "wb") as log:
            self.proc = subprocess.Popen(
                [sys.executable, "-u", str(Path(__file__).with_name("sionna_server.py")), self.depth,
                 "--port", str(SERVER_PORT), *self.extra], stdout=log, stderr=subprocess.STDOUT)
        deadline = time.time() + SETUP_LIMIT
        while b"Setup complete" not in self.log.read_bytes():
            if self.proc.poll() is not None or time.time() > deadline:
                raise ServerLost("no setup")
            time.sleep(0.5)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.connect(("127.0.0.1", SERVER_PORT))
        for message in self.locations.values():
            self.send_and_wait(message)

    def send_and_wait(self, message):
        try:
            self.sock.send(message)
            deadline = time.time() + STALL_LIMIT
            while time.time() < deadline:
                if select.select([self.sock], [], [], 1)[0]:
                    return self.sock.recv(4096)
                if self.proc.poll() is not None:
                    raise ServerLost(f"exit code {self.proc.returncode}")
        except OSError as error:
            raise ServerLost(str(error))
        raise ServerLost(f"no reply in {STALL_LIMIT} s")

    def stop(self):
        if self.proc is None:
            return
        if self.proc.poll() is None:
            # faulthandler prints the Python stacks, which shows where the server was stuck.
            self.proc.send_signal(signal.SIGUSR1)
            time.sleep(2)
            self.proc.kill()
        self.proc.wait()
        if self.sock:
            self.sock.close()
        self.proc = self.sock = None

    def request(self, message):
        """Return the reply to message, replacing the server as often as needed."""
        for _ in range(MAX_TRIES_PER_REQUEST):
            try:
                if self.proc is None:
                    self.start()
                return self.send_and_wait(message)
            except ServerLost as error:
                with open(self.out / "restarts.txt", "a") as record:
                    record.write(f"{time.strftime('%T')} server={self.count} reason={error} "
                                 f"pending={message.decode()}\n")
                self.stop()
        sys.exit(f"giving up after {MAX_TRIES_PER_REQUEST} servers failed on {message.decode()}")


def main():
    server = Server(sys.argv[1], sys.argv[2], sys.argv[3:])
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    # Bound before the server exists: ns-3's first request simply waits in the socket buffer.
    listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    listener.bind(("127.0.0.1", LISTEN_PORT))
    print("Proxy listening", flush=True)
    try:
        while True:
            message, address = listener.recvfrom(1024)
            if message.startswith(b"SHUTDOWN_SIONNA"):
                # Stay alive: run_one.sh treats the proxy exiting as a failure.
                server.stop()
                signal.pause()
            if message.startswith(b"LOC_UPDATE:"):
                server.locations[message.split(b",", 1)[0]] = message
            listener.sendto(server.request(message), address)
    finally:
        if server.proc is not None:
            server.proc.kill()


if __name__ == "__main__":
    main()
