"""Nonblocking UI adapter; connection, receives and retries run off the render thread."""
import queue
import socket
import threading
import time
from .protocol import JsonLines, encode, ProtocolError


class NetworkClient:
    def __init__(self):
        self.events = queue.Queue()
        self.outbound = queue.Queue()
        self.running = False
        self.sock = None
        self.token = None
        self.latency = None
        self.thread = None

    def connect(self, host, port, login):
        self.host, self.port, self.login = host, port, login
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True, name="game-network")
        self.thread.start()

    def send(self, kind, **data):
        self.outbound.put(dict(type=kind, **data))

    def close(self):
        self.running = False
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.sock.close()

    def _run(self):
        reconnect_start = None
        while self.running:
            try:
                self.sock = socket.create_connection((self.host, self.port), timeout=3)
                self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.sock.settimeout(.12)
                parser = JsonLines()
                self.sock.sendall(encode(dict(type="RESUME", token=self.token) if self.token else self.login))
                last_ping = 0
                while self.running:
                    now = time.monotonic()
                    if now - last_ping > 5:
                        self.sock.sendall(encode(dict(type="PING", stamp=now)))
                        last_ping = now
                    while not self.outbound.empty():
                        self.sock.sendall(encode(self.outbound.get_nowait()))
                    try:
                        chunk = self.sock.recv(8192)
                    except socket.timeout:
                        continue
                    if not chunk:
                        raise ConnectionError("伺服器已關閉連線")
                    for msg in parser.feed(chunk):
                        if msg["type"] == "LOGIN_OK":
                            self.token = msg["token"]
                            reconnect_start = None
                        elif msg["type"] == "RESUME_FAILED":
                            self.token = None
                            self.running = False
                        elif msg["type"] == "PONG":
                            stamp = msg.get("stamp")
                            if isinstance(stamp, (int, float)):
                                self.latency = int((time.monotonic() - stamp) * 1000)
                        self.events.put(msg)
            except (OSError, ProtocolError) as exc:
                if not self.running:
                    return
                if not self.token:
                    self.events.put(dict(type="CONNECTION_FAILED", message=f"無法連線至 {self.host}:{self.port}。請確認伺服器已啟動。"))
                    self.running = False
                    return
                reconnect_start = reconnect_start or time.monotonic()
                remaining = 30 - (time.monotonic() - reconnect_start)
                self.events.put(dict(type="RECONNECTING", remaining=max(0, int(remaining)), message="連線中斷，正在嘗試重連…"))
                # Discard actions queued against a stale revision; never replay them after reconnect.
                while not self.outbound.empty():
                    self.outbound.get_nowait()
                if remaining <= 0:
                    self.events.put(dict(type="CONNECTION_FAILED", message="重連逾時，請重新登入。"))
                    self.running = False
                    return
                time.sleep(.8)
            finally:
                if self.sock:
                    self.sock.close()
