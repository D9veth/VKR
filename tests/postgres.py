"""Every database test owns one disposable schema, even in a shared test database."""

import os
import secrets
from unittest import SkipTest


def isolated_dsn(case):
    url = os.getenv("SVERKA_TEST_DATABASE_URL")
    if not url:
        raise SkipTest("Для интеграционных тестов задайте SVERKA_TEST_DATABASE_URL")

    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    schema = "test_" + secrets.token_hex(10)

    def execute(statement):
        with psycopg.connect(url) as db:
            db.execute(sql.SQL(statement).format(sql.Identifier(schema)))

    execute("CREATE SCHEMA {}")
    case.addCleanup(execute, "DROP SCHEMA {} CASCADE")
    return make_conninfo(url, options=f"-c search_path={schema}")
