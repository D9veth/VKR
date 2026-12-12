"""Launch all five loopback-only components with a single command."""

import argparse
import os
import signal
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from sverka.services import PORTS, ROOT_PORT, ServiceError, call


def main():
    p = argparse.ArgumentParser(description="Сверка · локальная лаборатория")
    p.add_argument("--port", default=ROOT_PORT, type=int, help="Первый из пяти последовательных портов")
    p.add_argument("--model", type=Path, help="Локальный GGUF, требует llama-cpp-python")
    p.add_argument("--gpu", type=int, default=0, help="Для Metal укажите -1")
    p.add_argument("--open", action="store_true", help="Открыть браузер после запуска")
    options = p.parse_args()
    if not 1024 <= options.port <= 65531:
        p.error("Выберите порт от 1024 до 65531")
    if options.model:
        if not options.model.is_file():
            p.error("Файл GGUF не найден")
        import importlib.util

        if not importlib.util.find_spec("llama_cpp"):
            p.error("Установите зависимости из requirements-llm.txt")
        os.environ["SVERKA_GGUF"] = str(options.model.resolve())
        os.environ["SVERKA_GPU"] = str(options.gpu)
    os.environ["SVERKA_PORT"] = str(options.port)
    url = f"http://127.0.0.1:{options.port}/"
    for name in PORTS:
        os.environ.pop("SVERKA_" + name.upper(), None)
    if options.open:
        try:
            status = call("web", "/api/health", timeout=1)
            if (
                isinstance(status, dict)
                and set(status) == set(PORTS)
                and all(isinstance(s, dict) and s.get("ok") for s in status.values())
                and all(status[name].get("service") == name for name in PORTS if name != "web")
            ):
                print("Лаборатория уже работает. " + url)
                webbrowser.open(url)
                return
        except (ServiceError, ValueError):
            pass
    if not (os.environ.get("SVERKA_DATABASE_URL") or os.environ.get("PGDATABASE")):
        p.error(
            "Укажите SVERKA_DATABASE_URL либо PGDATABASE. Для запуска с готовой БД используйте docker compose up --build --wait"
        )
    try:
        from sverka.database import config

        config()
    except ModuleNotFoundError:
        p.error("Установите зависимости из requirements.txt")
    for offset in PORTS.values():
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", options.port + offset))
            except OSError as exc:
                p.error(f"Порт {options.port + offset} недоступен. {exc}")
    children = []

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        for role in ("stand", "agents", "reports", "source", "web"):
            env = os.environ.copy()
            if role != "web":
                for name in list(env):
                    if name.startswith("PG") or name in ("SVERKA_DATABASE_URL", "SVERKA_PASSWORD_FILE"):
                        del env[name]
            children.append(
                subprocess.Popen(
                    [sys.executable, "-B", "-m", "sverka.server", role],
                    cwd=Path(__file__).resolve().parent,
                    env=env,
                    # Only the launcher handles the terminal interrupt, then stops each child once.
                    start_new_session=True,
                )
            )
        for _ in range(80):
            if any(c.poll() is not None for c in children):
                raise RuntimeError("Один из процессов остановлен")
            try:
                if all(v["ok"] for v in call("web", "/api/health", timeout=3).values()):
                    break
            except ServiceError:
                pass
            time.sleep(0.15)
        else:
            raise RuntimeError("Превышено время запуска")
        print(f"\nСверка · {url}   Ctrl+C для остановки\n", flush=True)
        if options.open:
            webbrowser.open(url)
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        raise RuntimeError("Один из процессов аварийно завершился")
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    main()
