"""One-time import of an offline 1.0 or 1.1 journal into an empty PostgreSQL schema."""

from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from psycopg import sql

from sverka.database import config, ensure_schema, take_ownership
from sverka.registry import add_issues, now, seed

# The SQLite rowid also defined order and pagination in 1.1.
ORDER_KEYS = {
    "project": "seq",
    "worker": "seq",
    "job": "seq",
    "assignment": "id",
    "event": "seq",
    "issue": "seq",
}


def copy_table(source, target, table):
    definition = target.execute(
        """SELECT column_name, data_type FROM information_schema.columns
           WHERE table_schema=current_schema() AND table_name=%s""",
        (table,),
    )
    types = {row["column_name"]: row["data_type"] for row in definition}
    records = source.execute(f'SELECT rowid AS legacy_order, * FROM "{table}" ORDER BY rowid')
    fields = [col[0] for col in records.description[1:]]
    if set(fields) - types.keys():
        raise ValueError(f"Неизвестные поля в таблице {table}")
    ident = ORDER_KEYS[table]
    if ident not in fields:
        fields.append(ident)
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
        sql.Identifier(table),
        sql.SQL(",").join(map(sql.Identifier, fields)),
        sql.SQL(",").join(sql.Placeholder() for _ in fields),
    )
    count = 0
    for record in records:
        values = dict(record)
        values.setdefault(ident, values.pop("legacy_order"))
        if table == "job":
            for key, default in (("created", now()), ("title", "Проверка"), ("config", "{}")):
                if values.get(key) is None:
                    values[key] = default
        for field in fields:
            if types[field] == "boolean":
                if values[field] not in (0, 1):
                    raise ValueError(f"Неизвестное значение {table}.{field}")
                values[field] = bool(values[field])
        saved = target.execute(query, [values[k] for k in fields]).fetchone()
        for field in fields:
            expected, actual = values[field], saved[field]
            if expected is not None and types[field] == "jsonb":
                expected = json.loads(expected)
            if expected is not None and types[field] == "timestamp with time zone":
                expected = datetime.fromisoformat(expected)
                actual = datetime.fromisoformat(actual)
            if expected != actual:
                raise ValueError(f"Не совпало значение {table}.{field} в строке {count + 1}")
        count += 1
    # Validate parent links after all jobs are present, before changing the identity.
    if table == "job":
        target.execute("SET CONSTRAINTS ALL IMMEDIATE")
    # ALTER ... RESTART is transactional, including on a failed import.
    highest = target.execute(
        sql.SQL("SELECT COALESCE(MAX({}), 0) AS last FROM {}").format(
            sql.Identifier(ident), sql.Identifier(table)
        )
    ).fetchone()["last"]
    target.execute(
        sql.SQL("ALTER TABLE {} ALTER COLUMN {} RESTART WITH {}").format(
            sql.Identifier(table), sql.Identifier(ident), sql.Literal(highest + 1)
        )
    )
    return count


def migrate(path, dsn=None):
    uri = Path(path).resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as source:
        source.execute("PRAGMA trusted_schema=OFF")
        source.execute("BEGIN")
        if source.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Нарушена целостность исходного журнала")
        tables = {
            r[0]
            for r in source.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        version = source.execute("PRAGMA user_version").fetchone()[0]
        legacy = tables == {"job"} and version in (0, 1)
        if not legacy and (tables != set(ORDER_KEYS) or version != 2):
            raise ValueError("Ожидался журнал версии 1.0 или 1.1")
        source.row_factory = sqlite3.Row
        with take_ownership(*config(dsn)) as target, target.transaction():
            ensure_schema(target)
            for name in ORDER_KEYS:
                if target.execute(
                    sql.SQL("SELECT 1 FROM {} LIMIT 1").format(sql.Identifier(name))
                ).fetchone():
                    raise ValueError("В PostgreSQL уже есть записи. Для переноса нужна пустая база.")
            if legacy:
                seed(target)
            counts = {name: copy_table(source, target, name) for name in ORDER_KEYS if name in tables}
            if legacy:
                for row in target.execute(
                    """SELECT id, result FROM job WHERE state='done' AND kind IN ('single','import')
                       AND result IS NOT NULL ORDER BY seq"""
                ):
                    add_issues(target, row["id"], row["result"])
            return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Перенос журнала в пустую базу PostgreSQL")
    parser.add_argument("snapshot", type=Path, help="Копия, полученная с помощью SQLite backup")
    print(json.dumps(migrate(parser.parse_args().snapshot), ensure_ascii=False))
