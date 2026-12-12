"""Exercise the offline importer without keeping any user database in the repository."""

import json
import sqlite3
import unittest
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from sverka.jobs import Journal
from tests.postgres import isolated_dsn


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.dsn = isolated_dsn(self)
        from tools.import_sqlite import migrate

        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "журнал 1.db"
        self.transfer = lambda: migrate(self.path, self.dsn)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE job(id TEXT PRIMARY KEY,kind TEXT,title TEXT,created TEXT,state TEXT,
                        config TEXT,progress INTEGER DEFAULT 0,total INTEGER DEFAULT 0,error TEXT DEFAULT '',
                        result TEXT, review TEXT DEFAULT 'open',note TEXT DEFAULT '',version INTEGER DEFAULT 0,
                        duration_ms INTEGER DEFAULT 0,summary TEXT DEFAULT '{}')""")
            result = {"report": {"groups": [dict(key="B", status="conflict", observations=[])]}}
            db.execute(
                "INSERT INTO job(id,kind,state,note,result) VALUES('abc','import','done','Сверено',?)",
                (json.dumps(result),),
            )

    def test_old_journal_import(self):
        fingerprint = sha256(self.path.read_bytes()).digest()
        self.assertEqual(self.transfer(), {"job": 1})
        self.assertEqual(sha256(self.path.read_bytes()).digest(), fingerprint)
        with self.assertRaisesRegex(ValueError, "уже есть записи"):
            self.transfer()
        for _ in range(2):
            old = Journal(self.dsn)
            try:
                self.assertEqual(len(old.platform()["agents"]), 8)
                self.assertEqual(len(old.issues()), 1)
                job = old.get("abc")
                self.assertEqual(job["note"], "Сверено")
                self.assertFalse(job["team"])
                with self.assertRaisesRegex(RuntimeError, "уже открыт"):
                    self.transfer()
            finally:
                old.shutdown()

    def test_rollback_on_invalid_record(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO job(id,kind,state,result) VALUES('def','import','done','{}')")
        with self.assertRaises(KeyError):
            self.transfer()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE job SET result=NULL WHERE id='def'")
        self.assertEqual(self.transfer(), {"job": 2})

    def test_preserve_order_ids_and_decisions(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                PRAGMA user_version=2;
                ALTER TABLE job ADD COLUMN selection TEXT NOT NULL DEFAULT '{}';
                ALTER TABLE job ADD COLUMN position TEXT NOT NULL DEFAULT '{}';
                ALTER TABLE job ADD COLUMN stepwise INTEGER NOT NULL DEFAULT 0;
                ALTER TABLE job ADD COLUMN hold INTEGER NOT NULL DEFAULT 0;
                CREATE TABLE project(id TEXT, name TEXT, label TEXT, description TEXT);
                INSERT INTO project VALUES('catalog','Мой проект','мой проект','Текст');
                CREATE TABLE worker(id TEXT, name TEXT, label TEXT, role TEXT, revision INTEGER);
                INSERT INTO worker VALUES('a','Изменено','изменено','inspect',2);
                CREATE TABLE assignment(id INTEGER PRIMARY KEY, job TEXT, worker TEXT,
                    name TEXT, role TEXT, slot TEXT, assigned TEXT, steps INTEGER, units INTEGER);
                INSERT INTO assignment VALUES(21,'abc','a','Первый','inspect','inspect',
                                             '2026-12-01T01:02:03.004+00:00',1,2);
                CREATE TABLE event(seq INTEGER PRIMARY KEY, kind TEXT, message TEXT,
                    job TEXT, worker TEXT, data TEXT);
                INSERT INTO event VALUES(60,'assignment','Назначение','abc','a','{}');
                CREATE TABLE issue(id TEXT,job TEXT,card TEXT,status TEXT,evidence TEXT,
                    review TEXT,note TEXT,version INTEGER);
                INSERT INTO issue(rowid,id,job,card,status,evidence,review,note,version)
                     VALUES(35,'observation','abc','B','conflict','{}','check','Уточнить',3);
            """)
        self.assertEqual(sum(self.transfer().values()), 6)
        j = Journal(self.dsn)
        self.addCleanup(j.shutdown)
        self.assertEqual(j.get("abc")["workspace"], "Мой проект")
        self.assertEqual(j.get("abc")["team"][0]["name"], "Первый")
        self.assertEqual(j.events()[0]["agent"], "Первый")
        self.assertEqual(j.platform()["agents"][0]["last_id"], 21)
        issue = j.issues()[0]
        self.assertEqual((issue["seq"], issue["note"], issue["version"]), (35, "Уточнить", 3))
        j.decide(issue["id"], dict(review="accepted", note="Ок", version=3))
        self.assertEqual(j.events()[0]["seq"], 61)
        self.assertEqual(j.issues()[0]["version"], 4)
