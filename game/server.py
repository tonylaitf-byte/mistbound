"""Threaded AF_INET/SOCK_STREAM game server with authoritative rooms."""
import argparse
import hashlib
import hmac
import logging
import secrets
import socket
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .data import RECONNECT_SECONDS, TURN_SECONDS, default_team
from .engine import Battle, RuleError, validate_team
from .protocol import JsonLines, ProtocolError, encode

LOG = logging.getLogger("mist.server")


@dataclass(eq=False)
class Session:
    name: str
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    conn: object = None
    room: object = None
    side: int = 0
    disconnected_at: float = 0
    queued_size: int = 0
    account: bool = False


@dataclass(eq=False)
class Room:
    id: str
    players: list
    size: int
    selected: dict = field(default_factory=dict)
    battle: object = None
    deadline: float = 0
    bot_at: float = 0


class Connection:
    def __init__(self, sock):
        self.sock = sock
        self.send_lock = threading.Lock()
        self.session = None
        self.closed = False

    def send(self, message):
        if self.closed:
            return
        try:
            with self.send_lock:
                self.sock.sendall(encode(message))
        except OSError:
            self.close()

    def close(self):
        self.closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


class GameServer:
    def __init__(self, host="0.0.0.0", port=8765, db_path=None, reconnect_seconds=RECONNECT_SECONDS,
                 turn_seconds=TURN_SECONDS, bot_delay=.9):
        self.host, self.port = host, port
        self.reconnect_seconds, self.turn_seconds = reconnect_seconds, turn_seconds
        self.bot_delay = bot_delay
        self.lock = threading.RLock()
        self.sessions = {}
        self.rooms = []
        self.connections = set()
        self.running = False
        self.listener = None
        self.db = sqlite3.connect(str(db_path or ":memory:"), check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS accounts (name TEXT PRIMARY KEY, salt BLOB NOT NULL, password BLOB NOT NULL)")
        self.db.commit()

    def start(self):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind((self.host, self.port))
        self.listener.listen(32)
        self.listener.settimeout(.5)
        self.port = self.listener.getsockname()[1]
        self.running = True
        threading.Thread(target=self._accept, daemon=True, name="tcp-accept").start()
        threading.Thread(target=self._tick, daemon=True, name="room-clock").start()
        LOG.info("Listening at %s:%s", self.host, self.port)
        return self

    def stop(self):
        self.running = False
        if self.listener:
            self.listener.close()
        with self.lock:
            for conn in list(self.connections):
                conn.close()
        # Threads may still be finishing; the small SQLite handle is closed with the process.

    def _accept(self):
        while self.running:
            try:
                sock, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            sock.settimeout(25)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn = Connection(sock)
            with self.lock:
                self.connections.add(conn)
            threading.Thread(target=self._receive, args=(conn,), daemon=True, name="tcp-client").start()

    def _receive(self, conn):
        parser = JsonLines()
        conn.send(dict(type="WELCOME", version=1, message="霧境遠征 TCP 伺服器"))
        try:
            while self.running and not conn.closed:
                chunk = conn.sock.recv(8192)
                if not chunk:
                    break
                for message in parser.feed(chunk):
                    with self.lock:
                        try:
                            self._command(conn, message)
                        except (RuleError, ValueError, TypeError, KeyError) as exc:
                            conn.send(dict(type="ERROR", message=str(exc)))
        except (OSError, ProtocolError) as exc:
            if isinstance(exc, ProtocolError):
                conn.send(dict(type="ERROR", message=str(exc)))
        except Exception:
            LOG.exception("Client handler failed")
            conn.send(dict(type="ERROR", message="伺服器處理失敗，請重新連線"))
        finally:
            conn.close()
            with self.lock:
                self.connections.discard(conn)
                session = conn.session
                if session and session.conn is conn:
                    session.conn = None
                    session.disconnected_at = time.monotonic()
                    session.queued_size = 0
                    if session.room:
                        self._broadcast_room(session.room, "PEER_STATUS")
                    self._lobby()

    def _login(self, conn, msg):
        if conn.session:
            raise RuleError("已登入")
        name = msg.get("username", "")
        if not isinstance(name, str):
            raise RuleError("暱稱格式錯誤")
        name = name.strip()
        if not 2 <= len(name) <= 16 or any(ord(c) < 32 for c in name):
            raise RuleError("暱稱須為 2 至 16 字")
        guest = msg.get("guest", False) is True
        password = msg.get("password", "")
        account = self.db.execute("SELECT salt,password FROM accounts WHERE name=?", (name,)).fetchone()
        if guest:
            if account:
                raise RuleError("此名稱已有帳號，請使用帳號登入或更換暱稱")
        else:
            if not isinstance(password, str) or not 6 <= len(password) <= 128:
                raise RuleError("密碼須為 6 至 128 字元")
            if msg.get("register") is True:
                if account or any(s.name == name for s in self.sessions.values()):
                    raise RuleError("此名稱已被使用")
                salt = secrets.token_bytes(16)
                digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120000)
                self.db.execute("INSERT INTO accounts VALUES (?,?,?)", (name, salt, digest))
                self.db.commit()
            else:
                if not account:
                    raise RuleError("帳號或密碼錯誤")
                digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), account[0], 120000)
                if not hmac.compare_digest(digest, account[1]):
                    raise RuleError("帳號或密碼錯誤")
        existing = next((s for s in self.sessions.values() if s.name == name), None)
        if existing:
            if existing.conn:
                raise RuleError("此玩家已在線上，請更換暱稱")
            if not guest and existing.account:
                self._attach(conn, existing)
                return
            if existing.room:
                raise RuleError("此暱稱仍在對戰中，請使用原連線重連")
            self.sessions.pop(existing.token, None)
        session = Session(name=name, account=not guest)
        self.sessions[session.token] = session
        self._attach(conn, session)

    def _attach(self, conn, session):
        if session.conn and session.conn is not conn:
            raise RuleError("此連線仍在線上")
        session.conn = conn
        session.disconnected_at = 0
        conn.session = session
        conn.send(dict(type="LOGIN_OK", username=session.name, token=session.token,
                       online=sum(s.conn is not None for s in self.sessions.values()), resumed=bool(session.room)))
        if session.room:
            session.room.deadline = time.monotonic() + self.turn_seconds
            self._broadcast_room(session.room, "RESUMED")
        self._lobby()

    def _command(self, conn, msg):
        command = msg["type"]
        if command == "PING":
            conn.send(dict(type="PONG", stamp=msg.get("stamp")))
            return
        if command in ("LOGIN", "REGISTER"):
            if command == "REGISTER":
                msg["register"] = True
            self._login(conn, msg)
            return
        if command == "RESUME":
            if conn.session:
                raise RuleError("已登入，無法切換重連身分")
            token = msg.get("token")
            if not isinstance(token, str) or token not in self.sessions:
                conn.send(dict(type="RESUME_FAILED", message="重連機會已逾時，請重新登入"))
                return
            session = self.sessions[token]
            if session.disconnected_at and time.monotonic() - session.disconnected_at >= self.reconnect_seconds:
                conn.send(dict(type="RESUME_FAILED", message="重連機會已逾時，請重新登入"))
                return
            # A broken TCP connection may take a moment to report EOF. A valid
            # session token can replace it immediately; the old handler cannot
            # mark the replacement offline because it checks connection identity.
            if session.conn and session.conn is not conn:
                session.conn.close()
                session.conn = None
            self._attach(conn, session)
            return
        session = conn.session
        if not session:
            raise RuleError("請先登入")
        if command == "MATCH":
            size = msg.get("size", 3)
            if type(size) is not int or size not in (2, 3):
                raise RuleError("隊伍人數必須為 2 或 3")
            if session.room:
                if not session.room.battle or not session.room.battle.finished:
                    raise RuleError("已在房間中")
                self._detach(session)
            session.queued_size = size
            if msg.get("practice") is True:
                self._make_room(session, None, size)
            else:
                peer = next((s for s in self.sessions.values() if s is not session and s.conn and
                             not s.room and s.queued_size == size), None)
                if peer:
                    self._make_room(peer, session, size)
                else:
                    conn.send(dict(type="MATCH_WAIT", size=size, message="正在等待另一位遠征者…"))
            self._lobby()
        elif command == "CANCEL_MATCH":
            session.queued_size = 0
            conn.send(dict(type="MATCH_CANCELLED"))
            self._lobby()
        elif command == "TEAM_SELECT":
            room = session.room
            if not room or room.battle:
                raise RuleError("目前不在選角階段")
            if any(p and not p.conn for p in room.players):
                raise RuleError("等待對手重新連線")
            if session.side in room.selected:
                raise RuleError("隊伍已確認，請等待對手")
            room.selected[session.side] = validate_team(msg.get("team"), room.size)
            if len(room.selected) == 2:
                room.battle = Battle([room.selected[0], room.selected[1]])
                room.deadline = time.monotonic() + self.turn_seconds
                room.bot_at = time.monotonic() + self.bot_delay
                self._broadcast_room(room, "BATTLE_START")
            else:
                self._broadcast_room(room, "TEAM_STATUS")
        elif command == "USE_SKILL":
            room = session.room
            if not room or not room.battle:
                raise RuleError("目前不在戰鬥階段")
            if any(p and not p.conn for p in room.players):
                raise RuleError("對手離線，戰鬥暫停中")
            room.battle.act(session.side, msg.get("skill"), msg.get("target"),
                            actor_id=msg.get("actor"), revision=msg.get("revision"))
            room.deadline = time.monotonic() + self.turn_seconds
            room.bot_at = time.monotonic() + self.bot_delay
            self._broadcast_room(room, "GAME_OVER" if room.battle.finished else "TURN_RESULT")
        elif command == "LEAVE":
            if session.room:
                room = session.room
                if room.battle:
                    room.battle.forfeit(session.side)
                    self._broadcast_room(room, "GAME_OVER")
                else:
                    for p in room.players:
                        if p and p is not session and p.conn:
                            p.conn.send(dict(type="ROOM_CLOSED", message="對手離開了房間"))
                            p.room = None
                    if room in self.rooms:
                        self.rooms.remove(room)
                self._detach(session)
            session.queued_size = 0
            conn.send(dict(type="ROOM_LEFT"))
            self._lobby()
        else:
            raise RuleError("未知指令：" + command[:32])

    def _make_room(self, first, second, size):
        room = Room(secrets.token_hex(3).upper(), [first, second], size)
        for i, session in enumerate(room.players):
            if session:
                session.queued_size = 0
                session.room, session.side = room, i
        if second is None:
            room.selected[1] = default_team(size, ["warden", "rogue", "mage"] if size == 3 else ["knight", "mage"])
        self.rooms.append(room)
        self._broadcast_room(room, "MATCH_FOUND")

    def _detach(self, session):
        room = session.room
        session.room = None
        if room:
            room.players[session.side] = None
            if not any(room.players) and room in self.rooms:
                self.rooms.remove(room)

    def _broadcast_room(self, room, event):
        now = time.monotonic()
        players = [p.name if p else "暮影教官 · AI" for p in room.players]
        connected = [bool(p.conn) if p else True for p in room.players]
        grace = [max(0, self.reconnect_seconds - (now - p.disconnected_at))
                 if p and p.disconnected_at else 0 for p in room.players]
        for side, session in enumerate(room.players):
            if session and session.conn:
                message = dict(type=event, room=room.id, size=room.size, you=side, players=players,
                               connected=connected, reconnect_left=grace,
                               ready=[i in room.selected for i in (0, 1)],
                               turn_remaining=max(0, room.deadline - now))
                if room.battle:
                    message["state"] = room.battle.snapshot(side)
                session.conn.send(message)

    def _lobby(self):
        msg = dict(type="LOBBY", online=sum(s.conn is not None for s in self.sessions.values()),
                   waiting={str(size): sum(s.queued_size == size for s in self.sessions.values()) for size in (2, 3)})
        for s in self.sessions.values():
            if s.conn and not s.room:
                s.conn.send(msg)

    def _tick(self):
        while self.running:
            time.sleep(.15)
            with self.lock:
                now = time.monotonic()
                for token, session in list(self.sessions.items()):
                    if session.disconnected_at and now - session.disconnected_at >= self.reconnect_seconds:
                        room = session.room
                        if room and room.battle:
                            room.battle.forfeit(session.side, "重連逾時")
                            self._broadcast_room(room, "GAME_OVER")
                        elif room:
                            for p in room.players:
                                if p and p is not session:
                                    p.room = None
                                    if p.conn:
                                        p.conn.send(dict(type="ROOM_CLOSED", message="對手重連逾時，房間已關閉"))
                            if room in self.rooms:
                                self.rooms.remove(room)
                        self._detach(session)
                        self.sessions.pop(token, None)
                for room in list(self.rooms):
                    battle = room.battle
                    if not battle or battle.finished:
                        continue
                    if any(p and not p.conn for p in room.players):
                        room.deadline = now + self.turn_seconds
                        room.bot_at = now + self.bot_delay
                        continue
                    active_side = battle.active["owner"]
                    if room.players[active_side] is None and now >= room.bot_at:
                        battle.bot_action()
                    elif now >= room.deadline:
                        battle.act(active_side, "__rest")
                        battle._write("行動逾時，自動凝神休整。")
                    else:
                        continue
                    room.deadline = now + self.turn_seconds
                    room.bot_at = now + self.bot_delay
                    self._broadcast_room(room, "GAME_OVER" if battle.finished else "TURN_RESULT")


def main():
    parser = argparse.ArgumentParser(description="霧境遠征 TCP 對戰伺服器")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default="data/accounts.sqlite3")
    args = parser.parse_args()
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    server = GameServer(args.host, args.port, args.db).start()
    print(f"霧境遠征伺服器已啟動：{args.host}:{server.port}\n按 Ctrl+C 停止。", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
