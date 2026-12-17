"""Сверка HTTP entry point for the local single-user laboratory."""

from __future__ import annotations

import argparse
import csv
import json
import mimetypes
import os
import re
import signal
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .agents import BUDGET, MODES
from .fixture import SEED, dump
from .jobs import Journal, compare
from .rules import catalog
from .services import PORTS, ServiceError, address, call, private_handler

BASE = Path(__file__).resolve().parent.parent
WEB = BASE / "web"
DATA = BASE / "benchmark"
STATICS = {
    "/": "index.html",
    "/ui.css": "ui.css",
    "/app.js": "app.js",
    "/platform.js": "platform.js",
    "/agents.js": "agents.js",
    "/checks.js": "checks.js",
    "/platform.css": "platform.css",
    "/icons.svg": "icons.svg",
    "/favicon.svg": "favicon.svg",
}
FILES = {
    "episodes.csv": "results/episodes.csv",
    "ablation.csv": "ablation/summary.csv",
    "rotations.csv": "ablation/observations.csv",
    "by_stage.csv": "results/by_stage.csv",
    "causes.csv": "results/causes.csv",
    "choices.jsonl": "mistral/choices.jsonl",
    "context.csv": "context/results.csv",
    "context.json": "context/summary.json",
    "histories.jsonl": "context/histories.jsonl",
    "audit.json": "results/audit.json",
    "catalog.json": "data/catalog.json",
    "protocol.md": "protocol.md",
    "results.md": "results/results.md",
    "summary.json": "results/summary.json",
    "sensitivity.csv": "results/sensitivity.csv",
    "mistral.csv": "mistral/episodes.csv",
    "mistral.json": "mistral/summary.json",
    "manifest.json": "data/manifest.json",
    "cases.jsonl": "data/cases.jsonl",
    "oracle.jsonl": "data/oracle.jsonl",
}


def read_data(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def label_results():
    values = {"original": {}, "rotated": {}}
    with (DATA / "ablation/summary.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            values[row["setting"]][row["arm"]] = float(row["hit"])
    return values


def budget_results():
    """Both arms reuse context. Only the message order and the budget vary."""
    values = {"all": {}, "dev": {}, "holdout": {}}
    with (DATA / "results/sensitivity.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if row["cue"] == "normal" and row["mode"] in ("shared", "adaptive"):
                pair = values[row["split"]].setdefault(row["cap"], {})
                pair[row["mode"]] = float(row["hit"])
    return values


def status(journal):
    items = {"web": {"ok": journal.storage.ready(), "database": "PostgreSQL"}}
    for name in PORTS:
        if name == "web":
            continue
        try:
            items[name] = call(name, "/health", timeout=1)
            if name == "agents":
                items[name].update(call(name, "/status", {}, timeout=1))
        except ServiceError:
            items[name] = {"ok": False}
    return items


class Handler(BaseHTTPRequestHandler):
    server_version = "Sverka/" + __version__
    sys_version = ""

    def log_message(self, fmt, *args):
        if os.getenv("SVERKA_DEBUG") == "1":
            super().log_message(fmt, *args)

    def send(self, data, code=200, media="application/json", download=None):
        raw = data if isinstance(data, bytes) else dump(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", media + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'; connect-src 'self'",
        )
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def do_GET(self):
        self.handle_request(False)

    def do_HEAD(self):
        self.handle_request(False)

    def do_POST(self):
        self.handle_request(True)

    def handle_request(self, post):
        try:
            path = urlsplit(self.path).path
            if path == "/ready" and not post and self.server.role == "web":
                ok = self.server.journal.storage.ready()
                return self.send({"service": "web", "ok": ok, "database": "PostgreSQL"}, 200 if ok else 503)
            if path == "/health" and not post:
                return self.send({"service": self.server.role, "ok": True, "version": __version__})
            web = self.server.role == "web"
            if web:
                host = self.headers.get("Host", "").lower()
                origin = self.headers.get("Origin")
                allowed = {"localhost", "127.0.0.1"}
                if (
                    not host
                    or host.split(":")[0] not in allowed
                    or (origin and origin not in ("http://" + host, "https://" + host))
                ):
                    return self.send({"error": "Открывайте на localhost или 127.0.0.1"}, 403)
            args = {}
            if post:
                limit = 400000 if web else 12000000
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n <= limit or self.headers.get_content_type() != "application/json":
                    return self.send({"error": "Ожидается JSON допустимого размера"}, 400)
                args = json.loads(self.rfile.read(n).decode())
                if not isinstance(args, dict):
                    raise ValueError("Ожидался JSON-объект")
            if web:
                return self.gateway(path, args, post)
            if post:
                return self.send(self.server.handler(path, args))
            return self.send({"error": "Маршрут не найден"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            return
        except (KeyError, TypeError, UnicodeDecodeError, RecursionError, json.JSONDecodeError):
            self.send({"error": "Проверьте входные данные"}, 400)
        except ValueError as exc:
            self.send({"error": str(exc)[:300]}, 400)
        except (LookupError, FileNotFoundError):
            self.send({"error": "Запись не найдена"}, 404)
        except ServiceError as exc:
            self.send({"error": str(exc)}, 503)
        except Exception:
            traceback.print_exc()
            self.send({"error": "Внутренняя ошибка"}, 500)

    def gateway(self, path, args, post):
        journal = self.server.journal
        if not post:
            if path in STATICS:
                p = WEB / STATICS[path]
                return self.send(p.read_bytes(), media=mimetypes.guess_type(str(p))[0] or "text/plain")
            if path == "/api/health":
                return self.send(status(journal))
            if path == "/api/catalog":
                return self.send(
                    dict(families=catalog(), modes=MODES, seed=SEED, budget=BUDGET, version=__version__)
                )
            if path == "/api/pilot":
                main = read_data("results/summary.json")
                llm = read_data("mistral/summary.json") if (DATA / "mistral/summary.json").is_file() else None
                return self.send(dict(base=main, model=llm, labels=label_results(), budgets=budget_results()))
            if path == "/api/platform":
                return self.send(journal.platform())
            query = parse_qs(urlsplit(self.path).query, max_num_fields=12)
            project = query.get("project", [None])[0]
            if path == "/api/runs":
                return self.send(journal.history(project))
            if match := re.fullmatch(r"/api/issues/([a-f0-9]{14})", path):
                return self.send(journal.issues(ident=match[1]))
            if path in ("/api/events", "/api/issues"):
                cursor = query.get("before", [None])[0]
                if cursor and (not cursor.isdecimal() or len(cursor) > 18):
                    raise ValueError("Неверный номер записи")
                before = int(cursor) if cursor else None
                if path == "/api/issues":
                    return self.send(journal.issues(project, before=before))
                return self.send(
                    journal.events(
                        project,
                        before=before,
                        worker=query.get("worker", [None])[0],
                        job=query.get("job", [None])[0],
                        kind=query.get("kind", [None])[0],
                    )
                )
            if match := re.fullmatch(r"/api/agents/([a-f0-9]{14})", path):
                return self.send(journal.worker_details(match[1]))
            if path.startswith("/api/files/") and path[11:] in FILES:
                name = path[11:]
                return self.send(
                    (DATA / FILES[name]).read_bytes(), media="application/octet-stream", download=name
                )
        else:
            if path == "/api/runs":
                return self.send(journal.create(args), 202)
            if path == "/api/agents":
                return self.send(journal.create_worker(args), 201)
            if path == "/api/agents/actions":
                return self.send(journal.change_workers(args))
            if path == "/api/projects":
                return self.send(journal.change_project(args), 201)
            if match := re.fullmatch(r"/api/projects/(catalog|[a-f0-9]{14})", path):
                return self.send(journal.change_project(args, match[1]))
            if match := re.fullmatch(r"/api/issues/([a-f0-9]{14})/review", path):
                return self.send(journal.decide(match[1], args))
            if path == "/api/code":
                return self.send(call("source", "/inspect", args))
            if path == "/api/compare":
                return self.send(compare(args))
            if path == "/api/context":
                from .context import validate

                validate(args)
                trace = call("stand", "/timeline", args)
                rule = call("source", "/inspect", {"family": args["family"]})["symbols"][0]
                trial = call("agents", "/timeline", {"trace": trace, "fields": rule["fields"]})
                report = call("reports", "/timeline", {"trace": trace, "steps": trial["steps"]})
                return self.send(dict(summary=read_data("context/summary.json"), report=report, rule=rule))
        found = re.fullmatch(
            r"/api/runs/([a-f0-9]{14})(?:/(review|pause|resume|step|cancel|team|csv|json|md|repeat))?", path
        )
        if found:
            ident, act = found.groups()
            if post:
                if act in ("cancel", "pause", "resume", "step"):
                    return self.send(journal.control(ident, act))
                if act == "team":
                    return self.send(journal.change_team(ident, args))
                if act == "review":
                    return self.send(journal.review(ident, args))
                if act == "repeat":
                    return self.send(journal.repeat(ident), 202)
            else:
                job = journal.get(ident)
                if not act:
                    return self.send(job)
                if act in ("csv", "json", "md"):
                    if job["state"] != "done":
                        raise ValueError("Запуск ещё не завершён")
                    if act == "json":
                        return self.send(job, download=ident + ".json")
                    text = call("reports", "/csv" if act == "csv" else "/markdown", job)["text"]
                    return self.send(
                        text.encode(),
                        media="text/csv" if act == "csv" else "text/markdown",
                        download=ident + "." + act,
                    )
        self.send({"error": "Маршрут не найден"}, 404)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=list(PORTS))
    parser.add_argument("--listen", default="127.0.0.1")
    args = parser.parse_args()
    role = args.role
    server = ThreadingHTTPServer((args.listen, address(role)[1]), Handler)
    server.role = role
    if role == "web":
        server.journal = Journal()
    else:
        server.handler = private_handler(role)
    print(f"{role} · {args.listen}:{server.server_port}", flush=True)
    # With an exec-form entrypoint this process is PID 1 inside the container.
    # Convert the orchestrator's stop signal into the normal local shutdown path.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if role == "web":
            server.journal.shutdown()


if __name__ == "__main__":
    main()
