#!/usr/bin/env python3
"""Loopback-only Bluetooth controls for Audio Bridge."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATIC = Path(__file__).resolve().with_name("static")
MAC_PATTERN = r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}"
DEV = re.compile(rf"^Device ({MAC_PATTERN})(?: (.*))?$")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ACTIONS = {"pair": ("paired", True), "trust": ("trusted", True),
           "untrust": ("trusted", False), "connect": ("connected", True),
           "disconnect": ("connected", False)}


class Failure(Exception):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


def address_of(value):
    if not isinstance(value, str) or not re.fullmatch(MAC_PATTERN, value):
        raise Failure("Неверный Bluetooth-адрес.", 400)
    return value.upper()


def parse_devices(output):
    devices = {}
    for line in output.splitlines():
        match = DEV.fullmatch(line.strip())
        if match:
            addr, name = match.groups()
            devices[addr.upper()] = (name or addr)[:160]
    return devices


class Selection:
    def __init__(self, path=None):
        self.path = path or (
            Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
            / "audio-bridge/speaker"
        )

    def get(self):
        try:
            return address_of(self.path.read_text(encoding="ascii").strip())
        except (OSError, UnicodeError, Failure):
            return None



class BlueZ:
    name = "bluez"

    def __init__(self, binary, selection=None):
        self.binary = binary
        self.selection = selection or Selection()

    def ctl(self, *args, seconds=5, scan=False):
        env = {**os.environ, "LC_ALL": "C", "TERM": "dumb"}
        try:
            result = subprocess.run(
                [self.binary, "--timeout", str(seconds), *args],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding="utf-8", errors="replace", timeout=seconds + 3, env=env, check=False)
        except subprocess.TimeoutExpired as exc:
            raise Failure("BlueZ не ответил вовремя.", 504) from exc
        except OSError as exc:
            raise Failure("Не удалось запустить bluetoothctl.") from exc
        output = ANSI.sub("", result.stdout).replace("\r", "\n")
        # BlueZ 5.72 deliberately leaves noninteractive discovery running until its
        # timer, which may yield a nonzero exit even if StartDiscovery succeeded.
        if scan and re.search(r"^Discovery started\s*$", output, re.MULTILINE):
            return output
        if result.returncode or re.search(
                r"(?im)^(?:Failed to |No default controller available|.* not available$)", output):
            if "No default controller" in output:
                raise Failure("BlueZ не видит Bluetooth-адаптер.")
            if "NotReady" in output:
                raise Failure("Адаптер не готов. Проверьте питание и rfkill.")
            if "NotAuthorized" in output or "AccessDenied" in output:
                raise Failure("У пользователя сервиса нет разрешения BlueZ.")
            if "Authentication" in output:
                raise Failure("Колонка отклонила сопряжение. Включите на ней режим поиска.", 409)
            if "not available" in output:
                raise Failure("Устройство больше не видно. Запустите поиск снова.", 404)
            raise Failure("BlueZ не выполнил команду. Проверьте режим сопряжения и журнал Linux.", 409)
        if scan:
            raise Failure("BlueZ не подтвердил запуск поиска.", 504)
        return output

    def status(self):
        data = self.ctl("show")
        if not re.search(r"^Controller " + MAC_PATTERN, data, re.MULTILINE):
            raise Failure("BlueZ не видит Bluetooth-адаптер.")
        return {"backend": self.name, "powered": self.flag(data, "Powered"),
                "selected": self.selection.get()}

    @staticmethod
    def flag(out, field):
        return bool(re.search(rf"^\s*{field}: yes\s*$", out, re.MULTILINE))

    def devices(self):
        devices = parse_devices(self.ctl("devices"))
        flags = {field.lower(): parse_devices(self.ctl("devices", field))
                 for field in ("Paired", "Trusted", "Connected")}
        return sorted(
            [{"address": addr, "name": name,
              **{key: addr in values for key, values in flags.items()}}
             for addr, name in devices.items()],
            key=lambda d: (not d["connected"], not d["paired"], d["name"].casefold()))

    def discover(self):
        if not self.status()["powered"]:
            raise Failure("Включите Bluetooth-адаптер на сервере, затем повторите поиск.", 409)
        self.ctl("scan", "bredr", seconds=9, scan=True)
        return self.devices()

    def route(self, flag, address):
        script = Path(__file__).resolve().parent.parent / "scripts/bluetooth-reconnect.sh"
        try:
            result = subprocess.run(["/bin/bash", str(script), flag, address],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=35, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Failure("Не удалось настроить маршрут PipeWire.") from exc
        if result.returncode:
            raise Failure("Не удалось настроить маршрут PipeWire. Проверьте A2DP и журнал Linux.")

    def action(self, action, address):
        address = address_of(address)
        before = self.ctl("info", address)
        key, expected = ACTIONS[action]
        if action != "pair" and not self.flag(before, "Paired"):
            raise Failure("Сначала выполните сопряжение с колонкой.", 409)
        if action == "connect":
            self.route("--select", address)
        elif action == "disconnect":
            self.route("--disconnect", address)
        elif self.flag(before, key.title()) != expected:
            options = ("--agent", "NoInputNoOutput") if action == "pair" else ()
            self.ctl(*options, action, address, seconds=30 if action == "pair" else 15)
        after = self.ctl("info", address)
        if self.flag(after, key.title()) != expected:
            raise Failure("BlueZ не подтвердил изменение состояния.", 409)
        return self.devices()


class Mock:
    name = "mock"

    def __init__(self):
        self.items = {}
        self.selected = None

    def status(self):
        return {"backend": self.name, "powered": True, "selected": self.selected}

    def devices(self):
        return list(self.items.values())

    def discover(self):
        for addr, name in [("02:00:00:00:00:01", "Studio Speaker"),
                           ("02:00:00:00:00:02", "Travel Speaker")]:
            self.items.setdefault(addr, {"address": addr, "name": name, "paired": False,
                                         "trusted": False, "connected": False})
        return self.devices()

    def action(self, action, address):
        device = self.items.get(address)
        if device is None:
            raise Failure("Устройство не найдено. Запустите поиск снова.", 404)
        if action != "pair" and not device["paired"]:
            raise Failure("Сначала выполните сопряжение с колонкой.", 409)
        prop, enabled = ACTIONS[action]
        device[prop] = enabled
        if action == "connect":
            self.selected = address
        elif action == "disconnect" and self.selected == address:
            self.selected = None
        return self.devices()


class Server(ThreadingHTTPServer):
    def __init__(self, port, backend):
        super().__init__(("127.0.0.1", port), Handler)
        self.backend = backend
        self.operation = threading.Lock()
        self.host = "127.0.0.1:" + str(self.server_port)
        self.origin = "http://" + self.host

    def get_request(self):
        conn, address = super().get_request()
        conn.settimeout(6)
        return conn, address


class Handler(BaseHTTPRequestHandler):
    server_version = "AudioBridge"
    sys_version = ""

    def log_message(self, *_args):
        pass

    def respond(self, code, data, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def json_response(self, code, payload):
        self.respond(code, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def authorized_host(self):
        if self.headers.get_all("Host") != [self.server.host] or self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise Failure("Используйте локальный адрес панели.", 403)

    def guarded_api(self, method, payload=None):
        if not self.server.operation.acquire(blocking=False):
            raise Failure("Другая Bluetooth-операция ещё выполняется.", 409)
        try:
            bt = self.server.backend
            if method == "status":
                return {"status": bt.status(), "devices": bt.devices()}
            if method == "discover":
                return {"devices": bt.discover(), "status": bt.status()}
            return {"devices": bt.action(method, payload), "status": bt.status()}
        finally:
            self.server.operation.release()

    def do_GET(self):
        try:
            self.authorized_host()
            if self.path == "/api/status":
                return self.json_response(200, self.guarded_api("status"))
            files = {"/": ("index.html", "text/html; charset=utf-8"),
                     "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                     "/style.css": ("style.css", "text/css; charset=utf-8")}
            if self.path not in files:
                raise Failure("Страница не найдена.", 404)
            name, mime = files[self.path]
            self.respond(200, (STATIC / name).read_bytes(), mime)
        except Failure as exc:
            self.json_response(exc.status, {"error": str(exc)})

    def do_POST(self):
        try:
            self.authorized_host()
            if self.headers.get_all("Origin") != [self.server.origin]:
                raise Failure("Команда принимается только с локальной страницы.", 403)
            if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
                raise Failure("Ожидается JSON.", 415)
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,3}", lengths[0]):
                raise Failure("Недопустимый размер запроса.", 400)
            try:
                payload = json.loads(self.rfile.read(int(lengths[0])))
            except (ValueError, UnicodeError) as exc:
                raise Failure("Неверный JSON.", 400) from exc
            action = self.path.removeprefix("/api/")
            if not self.path.startswith("/api/") or action not in {"discover", *ACTIONS}:
                raise Failure("Неизвестная команда.", 404)
            keys = set() if action == "discover" else {"address"}
            if not isinstance(payload, dict) or set(payload) != keys:
                raise Failure("Неверные параметры.", 400)
            address = address_of(payload["address"]) if keys else None
            self.json_response(200, self.guarded_api(action, address))
        except Failure as exc:
            self.json_response(exc.status, {"error": str(exc)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mock", action="store_true", help="demo; does not control hardware")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be 1–65535")
    if args.mock:
        backend = Mock()
    else:
        if sys.platform != "linux":
            parser.error("BlueZ requires Linux; use --mock for the macOS demo")
        binary = shutil.which("bluetoothctl")
        if not binary:
            parser.error("bluetoothctl is missing; install BlueZ")
        backend = BlueZ(binary)
    with Server(args.port, backend) as server:
        print(f"Audio Bridge ({backend.name}): {server.origin}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
