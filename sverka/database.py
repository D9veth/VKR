"""PostgreSQL journal. Only web opens connections to it."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from datetime import timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = Path(__file__).with_name("schema.sql")
VERSION = 1


def config(dsn=None):
    """Accept a libpq DSN or standard PG* variables. Never guess a local database."""
    if dsn is None:
        dsn = os.environ.get("SVERKA_DATABASE_URL", "")
    if not dsn and not os.environ.get("PGDATABASE"):
        raise RuntimeError("Укажите SVERKA_DATABASE_URL либо PGDATABASE для подключения к PostgreSQL")
    kwargs = dict(connect_timeout=5, application_name="sverka", row_factory=api_row)
    if path := os.environ.get("SVERKA_PASSWORD_FILE"):
        kwargs["password"] = Path(path).read_text(encoding="utf-8").strip()
    return dsn, kwargs


def api_row(cursor):
    """Preserve the UTC timestamps used in JSON exports, including millisecond precision."""
    make_row = dict_row(cursor)
    dates = [col.name for col in cursor.description or () if col.type_code == 1184]  # timestamptz
    if not dates:
        return make_row

    def convert(values):
        row = make_row(values)
        for key in dates:
            if row[key] is not None:
                row[key] = row[key].astimezone(timezone.utc).isoformat(timespec="milliseconds")
        return row

    return convert


def take_ownership(dsn, kwargs):
    """A second gateway or importer must never interrupt the active gateway's runs."""
    db = psycopg.connect(dsn, autocommit=True, **kwargs)
    try:
        lease = db.execute(
            "SELECT pg_try_advisory_lock(current_schema()::regnamespace::oid::int, 8765) AS acquired"
        ).fetchone()
        if not lease["acquired"]:
            raise RuntimeError("Журнал уже открыт другим сервером или процессом переноса")
        return db
    except BaseException:
        db.close()
        raise


def ensure_schema(db):
    if not db.execute("SELECT to_regclass('journal_meta') AS meta").fetchone()["meta"]:
        db.execute(SCHEMA.read_text(encoding="utf-8"))
    meta = db.execute("SELECT version FROM journal_meta WHERE singleton").fetchone()
    if not meta or meta["version"] != VERSION:
        raise RuntimeError("Версия схемы журнала не поддерживается")


class Database:
    def __init__(self, dsn, initialize):
        self.dsn, self.kwargs = config(dsn)
        self.guard = threading.Lock()
        self.owner = take_ownership(self.dsn, self.kwargs)
        self.connections = ConnectionPool(
            self.dsn,
            kwargs=self.kwargs,
            min_size=1,
            max_size=8,
            timeout=6,
            check=ConnectionPool.check_connection,
            open=False,
        )
        try:
            with self.owner.transaction():
                ensure_schema(self.owner)
                self.generation = self.owner.execute(
                    "UPDATE journal_meta SET generation=generation+1 RETURNING generation"
                ).fetchone()["generation"]
                initialize(self.owner)
            self.connections.open()
        except BaseException:
            self.close()
            raise

    @contextmanager
    def transaction(self, *, write=False):
        with self.connections.connection() as db:
            if write:
                # Serialize short state transitions. A queued writer sees the latest
                # committed roster at READ COMMITTED, after acquiring this row.
                owner = db.execute(
                    "SELECT generation FROM journal_meta WHERE singleton FOR UPDATE"
                ).fetchone()
                if owner["generation"] != self.generation:
                    raise RuntimeError("Журнал передан другому серверу")
            else:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            yield db

    def ready(self):
        # A DB restart drops session locks. Only the last elected owner may reconnect.
        with self.guard:
            try:
                if self.owner.closed:
                    self.owner = take_ownership(self.dsn, self.kwargs)
                row = self.owner.execute("SELECT generation FROM journal_meta WHERE singleton").fetchone()
                if row and row["generation"] == self.generation:
                    return True
            except (psycopg.Error, RuntimeError, OSError):
                pass
            self.owner.close()
            return False

    def close(self):
        self.connections.close()
        with self.guard:
            self.owner.close()
