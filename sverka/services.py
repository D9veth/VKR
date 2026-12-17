"""Private service endpoints and the live version of the teaching fixture."""

from __future__ import annotations

import http.client
import json
import os
import secrets
import threading
import time
from dataclasses import asdict

from .agents import run
from .fixture import Case, Ticket, build, dump
from .inspector import inspect_request
from .replay import Recorded
from .reports import as_csv, as_md, process

ROOT_PORT = 8765
PORTS = {"web": 0, "agents": 1, "reports": 2, "source": 3, "stand": 4}


def address(name):
    key = "SVERKA_" + name.upper()
    if os.getenv(key):
        host, port = os.environ[key].rsplit(":", 1)
        return host, int(port)
    return "127.0.0.1", int(os.getenv("SVERKA_PORT", str(ROOT_PORT))) + PORTS[name]


class ServiceError(RuntimeError):
    pass


def call(service, path, body=None, timeout=30):
    """Only deployment-defined peers, no redirects and no proxy environment."""
    host, port = address(service)
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        if body is None:
            conn.request("GET", path)
        else:
            conn.request("POST", path, body=dump(body).encode(), headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        raw = response.read(12 * 1024 * 1024)
        obj = json.loads(raw)
        if response.status == 400:
            raise ValueError(obj.get("error", "Проверьте параметры"))
        if response.status != 200:
            raise ServiceError(f"{service} · {response.status}")
        return obj
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as e:
        raise ServiceError(f"Нет ответа от сервиса {service}") from e
    finally:
        conn.close()


class Stand:
    def __init__(self):
        self.boards = {}
        self.lock = threading.Lock()

    def handle(self, path, data):
        if path == "/timeline":
            from .context import make_trace, validate

            validate(data)
            return make_trace(**data)
        if path == "/open":
            c = Case(**data["case"])
            board, answer = build(c, data["repeat"])
            token = secrets.token_hex(16)
            with self.lock:
                now = time.monotonic()
                self.boards = {k: v for k, v in self.boards.items() if now - v[0] < 1800}
                if len(self.boards) >= 128:
                    raise ServiceError("Стенд занят")
                self.boards[token] = (now, board)
            return {
                "session": token,
                "tickets": [asdict(t) for t in board.tickets],
                "answer": asdict(answer),
                "case": c.uid,
                "symbol": board.symbol,
            }
        token = data["session"]
        with self.lock:
            if path == "/close":
                self.boards.pop(token, None)
                return {"ok": True}
            item = self.boards.get(token)
        if not item:
            raise ValueError("Сессия истекла")
        board = item[1]
        actions = {
            "/context": board.context,
            "/expected": board.expected,
            "/page": board.page,
            "/confirm": board.confirm,
        }
        if path not in actions:
            raise ValueError("Неизвестное действие")
        return {"value": actions[path](data["ref"])}


class RemoteBoard:
    """Same typed interface as the in-process board. No grading metadata."""

    def __init__(self, session, tickets):
        self.session = session
        self.tickets = tuple(Ticket(**t) for t in tickets)

    def request(self, path, ref):
        return call("stand", path, {"session": self.session, "ref": ref})["value"]

    def context(self, ref):
        return self.request("/context", ref)

    def expected(self, ref):
        return self.request("/expected", ref)

    def page(self, ref):
        return self.request("/page", ref)

    def confirm(self, ref):
        return self.request("/confirm", ref)


class Manager:
    def __init__(self):
        self.active = {}
        self.lock = threading.Lock()
        self.model_lock = threading.Lock()
        self.model = None

    def engine(self):
        path = os.environ.get("SVERKA_GGUF")
        if not path or not os.path.isfile(path):
            raise ValueError("Локальная модель не подключена")
        with self.model_lock:
            if not self.model:
                from .local_model import LocalModel

                self.model = LocalModel(path, gpu=int(os.getenv("SVERKA_GPU", "0")))
            return self.model

    def handle(self, path, data):
        if path == "/timeline":
            from .context import play

            return {"steps": play(data["trace"], data["fields"])}
        if path == "/status":
            with self.lock:
                return dict(
                    active=len(self.active),
                    gguf=bool(os.getenv("SVERKA_GGUF")),
                    loaded=self.model is not None,
                )
        if path == "/chunk":
            # The batch worker also uses the exact Board read contract.
            # The gateway grades these results separately.
            from .fixture import Board

            results = []
            for item in data["items"]:
                b = Board.restore(item["board"])
                results.append(
                    [
                        run(
                            b,
                            m,
                            data["budget"],
                            item["repeat"],
                            data["policy"],
                            detail=False,
                            team=data.get("team"),
                        )
                        for m in data["modes"]
                    ]
                )
            return {"results": results}
        if path not in ("/episode", "/advance"):
            raise ValueError("Неизвестная команда")
        b = RemoteBoard(data["session"], data["tickets"])
        with self.lock:
            self.active[b.session] = data["mode"]
        try:
            cursor = data.get("cursor") if path == "/advance" else None
            previous = len(cursor["choices"]) if cursor else 0
            playback = Recorded(data["decisions"][previous:]) if data["engine"] == "replay" else None
            result = run(
                b,
                data["mode"],
                data["budget"],
                data["repeat"],
                data["policy"],
                model=self.engine() if data["engine"] == "gguf" else playback,
                team=data.get("team"),
                cursor=cursor,
                one_step=path == "/advance",
            )
            if playback:
                if "cursor" not in result:
                    playback.finish()
                for step in result.get("cursor", result)["log"]:
                    if step["stage"] == "inspect":
                        step["note"] = "Решение Mistral из записи пилота"
            return result
        finally:
            with self.lock:
                self.active.pop(b.session, None)


def private_handler(service):
    if service == "agents":
        return Manager().handle
    if service == "stand":
        return Stand().handle
    if service == "reports":

        def reports(path, data):
            if path == "/timeline":
                from .context import grade

                return grade(data["trace"], data["steps"])
            if path == "/process":
                return process(data)
            if path == "/markdown":
                return {"text": as_md(data)}
            if path == "/csv":
                return {"text": as_csv(data)}
            raise ValueError("Нет такого обработчика")

        return reports
    if service == "source":

        def inspector(path, data):
            if path != "/inspect":
                raise ValueError("Нет такого обработчика")
            return inspect_request(data)

        return inspector
    raise ValueError("Неизвестный сервис")
