#!/usr/bin/env python3
"""Su Dedektifleri – Gölet Yarışı yerel sunucusu.

Yalnızca Python standart kütüphanesi kullanılır (ek paket gerekmez).
Başlatma:   python3 server.py          (varsayılan port 8000)
            python3 server.py --port 8080
iPad'ler aynı Wi-Fi'de Safari'den ekrana yazılan adrese girer.
"""

import argparse
import json
import mimetypes
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from board import BOARD, START, FINISH
from game import Room, GameError, new_code

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")
LONG_POLL_S = 20
ROOM_TTL_MS = 8 * 3600 * 1000
MAX_ROOMS = 300


class Hub:
    """Bütün odalar, tek kilit ve durum değişince uyanan koşul değişkeni."""

    def __init__(self):
        self.rooms = {}
        self.cond = threading.Condition()

    def get(self, code):
        room = self.rooms.get((code or "").strip().upper())
        if not room:
            raise GameError("Bu kodla bir oda bulunamadı.", 404)
        return room

    def ticker(self, stop):
        while not stop.is_set():
            with self.cond:
                changed = False
                now = int(time.time() * 1000)
                for code, room in list(self.rooms.items()):
                    if room.tick():
                        changed = True
                    if now - room.touched > ROOM_TTL_MS:
                        del self.rooms[code]
                if changed:
                    self.cond.notify_all()
            stop.wait(0.1)


HUB = Hub()


def board_payload():
    nodes = []
    for n in BOARD.values():
        d = {k: n[k] for k in ("id", "x", "y", "type", "next")}
        for k in ("branch", "arm", "jump_to"):
            if k in n:
                d[k] = n[k]
        nodes.append(d)
    return {"nodes": nodes, "start": START, "finish": FINISH,
            "width": 1600, "height": 1000}


class Handler(BaseHTTPRequestHandler):
    server_version = "GoletYarisi/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # sessiz
        pass

    # ---------------------------------------------------------- yanıtlar
    def _send(self, status, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, e):
        self._send(e.status, {"error": str(e)})

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 10_000:
            raise GameError("İstek çok büyük.", 413)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            raise GameError("Geçersiz istek.")
        if not isinstance(data, dict):
            raise GameError("Geçersiz istek.")
        return data

    # ---------------------------------------------------------- GET
    def do_GET(self):
        url = urlparse(self.path)
        try:
            if url.path == "/api/state":
                return self._state(parse_qs(url.query))
            if url.path == "/api/board":
                return self._send(200, board_payload())
            return self._static(url.path)
        except GameError as e:
            self._error(e)

    def _static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        full = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if not full.startswith(STATIC) or not os.path.isfile(full):
            return self._send(404, {"error": "Bulunamadı"})
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            self._send(200, f.read(), ctype)

    def _state(self, q):
        code = (q.get("code") or [""])[0]
        token = (q.get("token") or [""])[0]
        try:
            since = int((q.get("v") or ["-1"])[0])
        except ValueError:
            since = -1
        end = time.time() + LONG_POLL_S
        with HUB.cond:
            room = HUB.get(code)
            player = room.player_by_token(token)
            player.last_seen = room.now()
            while room.version == since and time.time() < end:
                HUB.cond.wait(timeout=max(0.05, end - time.time()))
                if HUB.rooms.get(room.code) is not room:
                    raise GameError("Oda kapandı.", 404)
            view = room.view(player.pid)
        self._send(200, view)

    # ---------------------------------------------------------- POST
    def do_POST(self):
        url = urlparse(self.path)
        try:
            data = self._body()
            with HUB.cond:
                result = self._action(url.path, data)
                HUB.cond.notify_all()
            self._send(200, result)
        except GameError as e:
            self._error(e)

    def _action(self, path, data):
        if path == "/api/create":
            if len(HUB.rooms) >= MAX_ROOMS:
                raise GameError("Sunucu şu an çok dolu, biraz sonra tekrar dene.", 503)
            code = new_code(HUB.rooms)
            room = Room(code)
            p = room.add_player(data.get("name"))
            HUB.rooms[code] = room
            return {"code": code, "token": p.token, "state": room.view(p.pid)}
        if path == "/api/join":
            room = HUB.get(data.get("code"))
            p = room.add_player(data.get("name"))
            return {"code": room.code, "token": p.token, "state": room.view(p.pid)}

        room = HUB.get(data.get("code"))
        player = room.player_by_token(data.get("token"))
        room.tick()
        if path == "/api/start":
            room.start(player.pid, data.get("team_count"))
        elif path == "/api/teams":
            room.set_team_count(player.pid, data.get("team_count"))
        elif path == "/api/captain":
            room.captain_vote(player.pid, data.get("index"))
        elif path == "/api/roll":
            room.roll(player.pid)
        elif path == "/api/choose":
            room.choose(player.pid, data.get("side"))
        elif path == "/api/vote":
            room.vote(player.pid, data.get("option"))
        elif path == "/api/lobby":
            room.back_to_lobby(player.pid)
        else:
            raise GameError("Bilinmeyen istek.", 404)
        return {"state": room.view(player.pid)}


def lan_addresses():
    addrs = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))   # paket gönderilmez, sadece arayüz seçilir
        addrs.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addrs.add(info[4][0])
    except OSError:
        pass
    return sorted(a for a in addrs if not a.startswith("127."))


def make_server(host, port):
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    return srv


def main():
    ap = argparse.ArgumentParser(description="Gölet Yarışı sunucusu")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    ap.add_argument("--host", default="0.0.0.0")
    args = ap.parse_args()
    srv = make_server(args.host, args.port)
    stop = threading.Event()
    threading.Thread(target=HUB.ticker, args=(stop,), daemon=True).start()
    print("\n  Su Dedektifleri – Gölet Yarışı çalışıyor!\n")
    print(f"  Bu bilgisayarda:  http://localhost:{args.port}")
    for a in lan_addresses():
        print(f"  iPad'lerden:      http://{a}:{args.port}")
    print("\n  Durdurmak için Ctrl+C\n", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        srv.server_close()


if __name__ == "__main__":
    main()
