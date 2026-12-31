"""Paired TLS transport. No plaintext command or audio listener."""
from pathlib import Path
import queue
import select
import socket
import ssl
import sys
import threading
import time

PAIR = Path(__file__).resolve().parent / ".cache" / "wifi"
PORT = 43821
GREETING = b"STACKCHAN 1\n"


def server_context(folder):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(folder / "mac.pem", folder / "mac.key")
    context.load_verify_locations(cafile=str(folder / "ca.pem"))
    context.verify_mode = ssl.CERT_REQUIRED
    return context


def validate_pair(identity, folder=PAIR):
    paired = (folder / "device").read_text().strip()
    if not paired or (identity and identity != paired):
        raise ValueError("Wi-Fi 与 USB 绑定的设备不一致，请重新配对")
    return paired


class NetworkPort:
    """The same bounded line + PCM stream the USB bridge consumes."""
    def __init__(self, sock):
        self.sock = sock
        self.timeout = 6
        self.buffer = bytearray()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.sock.close()

    @property
    def in_waiting(self):
        return bool(self.buffer or self.sock.pending() or select.select([self.sock], [], [], 0)[0])

    def write(self, data):
        self.sock.settimeout(5)
        self.sock.sendall(data)
        return len(data)

    def _read(self, limit, line):
        until = time.monotonic() + self.timeout
        while True:
            end = self.buffer.find(b"\n", 0, limit) + 1 if line else 0
            if end or len(self.buffer) >= limit:
                n = end or limit
                data = bytes(self.buffer[:n])
                del self.buffer[:n]
                return data
            try:
                self.sock.settimeout(max(.01, until - time.monotonic()))
                chunk = self.sock.recv(16384)
            except TimeoutError:
                if line and not self.buffer:
                    return b""
                raise
            if not chunk:
                raise ConnectionError("Wi-Fi 已断开")
            self.buffer.extend(chunk)
            if time.monotonic() >= until:
                raise TimeoutError("Wi-Fi 接收超时")

    def readline(self, limit):
        return self._read(limit, True)

    def read(self, size):
        return self._read(size, False)


class Listener:
    """Only an authenticated, idle board can signal a USB-to-Wi-Fi switch."""
    def __init__(self, folder=PAIR, *, address="", port=PORT):
        self.context = server_context(folder)
        self.ready = queue.Queue(maxsize=1)
        self.socket = socket.socket()
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if not address and sys.platform == "darwin":
            interface = (folder / "interface").read_text().strip()
            # Darwin IP_BOUND_IF: follow this interface across DHCP changes.
            self.socket.setsockopt(socket.IPPROTO_IP, getattr(socket, "IP_BOUND_IF", 25),
                                   socket.if_nametoindex(interface))
        self.socket.bind((address, port))
        self.socket.listen(3)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                raw, _ = self.socket.accept()
            except OSError:
                return
            sock = raw
            try:
                raw.settimeout(5)
                raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                raw.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                if sys.platform == "darwin":
                    raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPALIVE, 5)
                    raw.setsockopt(socket.IPPROTO_TCP, getattr(socket, "TCP_KEEPINTVL", 0x101), 2)
                    raw.setsockopt(socket.IPPROTO_TCP, getattr(socket, "TCP_KEEPCNT", 0x102), 3)
                sock = self.context.wrap_socket(raw, server_side=True)
                peer = NetworkPort(sock)
                peer.timeout = 210  # Finish a long voice turn on USB first.
                if peer.readline(100) == GREETING:
                    peer.timeout = 6
                    peer.buffer[:0] = GREETING
                    self.ready.put_nowait(peer)
                    sock = None
            except (OSError, queue.Full):
                pass
            finally:
                if sock is not None:
                    sock.close()

    def take(self):
        try:
            return self.ready.get_nowait()
        except queue.Empty:
            return None
