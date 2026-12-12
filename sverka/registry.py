"""PostgreSQL registry of logical executors, projects and observation decisions.

The browser never creates a new kind of operation. A worker is an identity
that can occupy one particular role on the built-in card fixture.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

from .agents import (
    ACTIONS,
    COST,
    GENERAL,
    POSITIONS,
    ROLES,
    STAGES,
    requirements,
    skill,
)
from .fixture import dump
from .reports import REVIEWS

DEFAULT_PROJECT = "catalog"
BUSY = ("queued", "running", "paused", "cancelling")
ROLES_BY_ID = dict(zip(STAGES, ROLES)) | {"general": "Универсальный"}
SEED_AGENTS = [
    ("intake-01", "inspect"),
    ("rules-01", "plan"),
    ("reader-01", "observe"),
    ("verify-01", "verify"),
]
SEED_AGENTS += [(f"general-{n:02}", "general") for n in range(1, len(GENERAL) + 1)]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def uid():
    return secrets.token_hex(7)


def name_for(value):
    if not isinstance(value, str):
        raise ValueError("Укажите название")
    name = " ".join(value.split())
    if (
        not 1 <= len(name) <= 48
        or not name[0].isalnum()
        or not all(c.isalnum() or c in " _.-()№«»" for c in name)
    ):
        raise ValueError(
            "До 48 знаков. Начните с буквы или цифры. Допустимы пробел, точка, дефис и скобки."
        )
    return name


def required(db, table, ident):
    if not isinstance(ident, str) or not (
        row := db.execute(f"SELECT * FROM {table} WHERE id=%s", (ident,)).fetchone()
    ):
        raise LookupError("Запись не найдена")
    return dict(row)


def revision(row, value, key="revision"):
    if type(value) is not int or row[key] != value:
        raise ValueError("Данные изменились в другой вкладке. Обновите страницу.")


def record(db, kind, message, *, project=None, job=None, worker=None, data=None):
    db.execute(
        "INSERT INTO event(created,kind,message,project,job,worker,data) VALUES(%s,%s,%s,%s,%s,%s,%s)",
        (now(), kind, message, project, job, worker, dump(data or {})),
    )


def logbook(db, *, project=None, job=None, worker=None, kind=None, limit=150, before=None):
    clauses, params = [], []
    for name, value in (("job", job), ("worker", worker), ("project", project), ("kind", kind)):
        if value is not None:
            clauses.append("e." + name + "=%s")
            params.append(value)
    if before is not None:
        clauses.append("e.seq<%s")
        params.append(before)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    rows = db.execute(
        """SELECT e.*,COALESCE(a.name,w.name) AS agent,j.title AS title,p.name AS workspace
                  FROM event e LEFT JOIN worker w ON e.worker=w.id LEFT JOIN assignment a ON a.job=e.job AND a.worker=e.worker
                  LEFT JOIN job j ON e.job=j.id LEFT JOIN project p ON e.project=p.id"""
        + where
        + " ORDER BY e.seq DESC LIMIT %s",
        (*params, limit),
    )
    return list(rows)


def team_for(db, ident):
    return [
        dict(r)
        for r in db.execute(
            """SELECT worker AS id,slot,role,name,assigned,steps,units
                                    FROM assignment WHERE job=%s ORDER BY assignment.id""",
            (ident,),
        )
    ]


def schedule_slots(opts):
    if opts["kind"] == "import":
        return ()
    return requirements(opts["mode"] if opts["kind"] == "single" else "series")


def check_selection(db, opts, selection):
    expected = schedule_slots(opts)
    if not isinstance(selection, dict) or set(selection) - set(expected):
        raise ValueError("Проверьте роли команды")
    if any(not isinstance(ident, str) for ident in selection.values()) or len(selection) != len(
        set(selection.values())
    ):
        raise ValueError("Один агент не может занимать две позиции")
    for slot, worker in selection.items():
        row = required(db, "worker", worker)
        if row["role"] != skill(slot) or row["state"] == "archived":
            raise ValueError("Выбранный агент недоступен для этой роли")


def add_issues(db, ident, result):
    for group in result["report"].get("groups", ()):
        if group["status"] in ("finding", "conflict", "unstable", "incomplete"):
            db.execute(
                "INSERT INTO issue(id,job,card,status,evidence) VALUES(%s,%s,%s,%s,%s) ON CONFLICT (job,card) DO NOTHING",
                (uid(), ident, group["key"], group["status"], dump(group)),
            )


def seed(db):
    stamp = now()
    db.execute(
        """INSERT INTO project(id,name,label,description,created) VALUES(%s,%s,%s,%s,%s)
           ON CONFLICT (id) DO NOTHING""",
        (DEFAULT_PROJECT, "Картотека", "картотека", "Учебный стенд", stamp),
    )
    if not db.execute("SELECT 1 FROM worker LIMIT 1").fetchone():
        for name, role in SEED_AGENTS:
            db.execute(
                "INSERT INTO worker(id,name,label,role,created) VALUES(%s,%s,%s,%s,%s)",
                (uid(), name, name, role, stamp),
            )
        record(db, "registry", "Создан пул из восьми исполнителей")


def setup(db):
    seed(db)
    stamp = now()
    # Do not automatically run work after downtime. A saved checkpoint is resumable.
    for row in db.execute(
        """SELECT id,project,state,cursor IS NOT NULL AS saved
           FROM job WHERE state IN ('queued','running','cancelling') ORDER BY seq"""
    ).fetchall():
        if row["state"] == "cancelling":
            state = "cancelled"
        elif row["state"] == "queued" or row["saved"]:
            state = "paused"
        else:
            state = "interrupted"
        db.execute(
            """UPDATE job SET state=%s,hold=false,finished=%s,error=%s,reason='',
               cursor=CASE WHEN %s='paused' THEN cursor ELSE NULL END WHERE id=%s""",
            (
                state,
                None if state == "paused" else stamp,
                "Прервано перезапуском. Можно повторить." if state == "interrupted" else "",
                state,
                row["id"],
            ),
        )
        record(db, state, "Сервер перезапущен", project=row["project"], job=row["id"])


def busy(db):
    sql = """SELECT a.worker,j.id,j.state,j.title,j.project,p.name AS workspace,j.total,j.progress,j.position,j.hold,j.kind
           FROM assignment a JOIN job j ON j.id=a.job JOIN project p ON p.id=j.project
           WHERE j.state IN ('queued','running','paused','cancelling')"""
    return {r["worker"]: r for r in db.execute(sql)}


def roster(db):
    assignments = busy(db)
    sql = """SELECT w.id,w.name,w.role,w.state,w.revision,w.created,COUNT(a.id) AS jobs,
       COALESCE(SUM(a.steps),0) AS steps, COALESCE(SUM(a.units),0) AS units,
       MAX(a.assigned) AS last_assigned, COALESCE(MAX(a.id),0) AS last_id
       FROM worker w LEFT JOIN assignment a ON w.id=a.worker GROUP BY w.id ORDER BY w.seq"""
    items = []
    for row in db.execute(sql):
        work = assignments.get(row["id"])
        status = row["state"]
        if work:
            status = (
                "draining" if row["state"] == "paused" else "held" if work["state"] == "paused" else "busy"
            )
        elif status == "enabled":
            status = "available"
        items.append(dict(row, active=work, status=status))
    return items


def assign(db, ident, opts, selection, workers):
    # A resumed run keeps the immutable roster it first acquired.
    attached = team_for(db, ident)
    if attached:
        return attached, ""
    chosen = {}
    pinned = set(selection.values())
    for slot in schedule_slots(opts):
        if slot in selection:
            agent = next((a for a in workers if a["id"] == selection[slot]), None)
            if not agent or agent["state"] == "archived":
                return [], "Назначенный агент в архиве"
            if agent["status"] != "available":
                return [], f"Ожидание {agent['name']}"
        else:
            candidates = [
                a
                for a in workers
                if a["role"] == skill(slot)
                and a["status"] == "available"
                and a["id"] not in pinned
                and a["id"] not in chosen
            ]
            if not candidates:
                return [], "Нет свободного агента для роли «" + POSITIONS[slot] + "»"
            agent = min(candidates, key=lambda x: x["last_id"])
        chosen[agent["id"]] = (agent, slot)
    for agent, slot in chosen.values():
        db.execute(
            "INSERT INTO assignment(job,worker,name,role,slot,assigned) VALUES(%s,%s,%s,%s,%s,%s)",
            (ident, agent["id"], agent["name"], agent["role"], slot, now()),
        )
    return team_for(db, ident), ""


class Registry:
    """Operations use the same transaction boundary as the run journal."""

    def change_project(self, data, ident=None):
        if set(data) - {"name", "description", "revision"}:
            raise ValueError("Неизвестный параметр проекта")
        title = name_for(data.get("name"))
        desc = data.get("description", "")
        if not isinstance(desc, str) or len(desc) > 320:
            raise ValueError("Описание проекта до 320 знаков")
        with self.db(write=True) as db:
            if db.execute(
                "SELECT 1 FROM project WHERE label=%s AND id!=%s", (title.casefold(), ident or "")
            ).fetchone():
                raise ValueError("Такой проект уже есть")
            if ident:
                row = required(db, "project", ident)
                revision(row, data.get("revision"))
                db.execute(
                    "UPDATE project SET name=%s,label=%s,description=%s,revision=revision+1 WHERE id=%s",
                    (title, title.casefold(), desc.strip(), ident),
                )
                message = "Изменены настройки проекта"
            else:
                ident = uid()
                db.execute(
                    "INSERT INTO project(id,name,label,description,created) VALUES(%s,%s,%s,%s,%s)",
                    (ident, title, title.casefold(), desc.strip(), now()),
                )
                message = "Создан проект «" + title + "»"
            record(db, "project", message, project=ident)
            return {"id": ident}

    def create_worker(self, data):
        if set(data) != {"name", "role"} or data.get("role") not in tuple(ROLES_BY_ID):
            raise ValueError("Выберите роль агента")
        name, role = name_for(data["name"]), data["role"]
        agent = uid()
        with self.db(write=True) as db:
            if db.execute("SELECT 1 FROM worker WHERE label=%s", (name.casefold(),)).fetchone():
                raise ValueError("Такое имя уже занято, в том числе в архиве")
            db.execute(
                "INSERT INTO worker(id,name,label,role,created) VALUES(%s,%s,%s,%s,%s)",
                (agent, name, name.casefold(), role, now()),
            )
            record(db, "agent", "Создан агент с ролью «" + ROLES_BY_ID[role] + "»", worker=agent)
        self.dispatch()
        return {"id": agent}

    def change_workers(self, data):
        action = data.get("action")
        selection = data.get("items")
        if (
            not isinstance(selection, list)
            or not 1 <= len(selection) <= 128
            or action not in ("pause", "resume", "archive", "restore", "rename", "role")
        ):
            raise ValueError("Некорректная команда управления агентами")
        if action in ("rename", "role") and len(selection) != 1:
            raise ValueError("Выберите одного агента")
        if action == "role" and data.get("role") not in tuple(ROLES_BY_ID):
            raise ValueError("Выберите роль агента")
        extra = {"rename": {"name"}, "role": {"role"}}.get(action, set())
        if set(data) - ({"items", "action"} | extra):
            raise ValueError("Неизвестный параметр агента")
        rules = {
            "pause": ("enabled", "paused", "Выдача новых проверок остановлена"),
            "resume": ("paused", "enabled", "Выдача новых проверок возобновлена"),
            "archive": ("paused", "archived", "Агент перенесён в архив"),
            "restore": ("archived", "paused", "Агент восстановлен на паузе"),
        }
        with self.db(write=True) as db:
            active = busy(db)
            seen = set()
            for item in selection:
                if not isinstance(item, dict) or set(item) != {"id", "revision"}:
                    raise ValueError("Требуются идентификатор и версия")
                row = required(db, "worker", item["id"])
                agent = row["id"]
                revision(row, item["revision"])
                if agent in seen:
                    raise ValueError("Повтор агента")
                seen.add(agent)
                if action in ("role", "archive"):
                    reserved = any(
                        agent in v["selection"].values()
                        for v in db.execute("SELECT selection FROM job WHERE state IN ('queued','paused')")
                    )
                    if reserved or agent in active:
                        raise ValueError("Агент назначен на незавершённую проверку")
                if action == "role":
                    role = data["role"]
                    if row["state"] == "archived" or role == row["role"]:
                        raise ValueError("Выберите другую роль у действующего агента")
                    db.execute("UPDATE worker SET role=%s,revision=revision+1 WHERE id=%s", (role, agent))
                    message = f"Роль изменена с «{ROLES_BY_ID[row['role']]}» на «{ROLES_BY_ID[role]}»"
                elif action == "rename":
                    name = name_for(data.get("name"))
                    if db.execute(
                        "SELECT 1 FROM worker WHERE label=%s AND id!=%s", (name.casefold(), agent)
                    ).fetchone():
                        raise ValueError("Такое имя уже занято")
                    db.execute(
                        "UPDATE worker SET name=%s,label=%s,revision=revision+1 WHERE id=%s",
                        (name, name.casefold(), agent),
                    )
                    message = f"Имя изменено с {row['name']} на {name}"
                else:
                    source, target, message = rules[action]
                    if row["state"] != source:
                        raise ValueError("Команда не подходит к текущему состоянию агента")
                    db.execute(
                        "UPDATE worker SET state=%s,revision=revision+1 WHERE id=%s", (target, agent)
                    )
                record(db, "agent", message, worker=agent)
        self.dispatch()
        return {"updated": len(selection)}

    def change_team(self, ident, data):
        """Edit planned slots only. A started or checkpointed job keeps its original team."""
        if set(data) != {"selection", "team_revision"}:
            raise ValueError("Нужны состав команды и версия назначения")
        with self.db(write=True) as db:
            job = required(db, "job", ident)
            if job["state"] not in ("queued", "paused") or job["started"] or job["kind"] == "import":
                raise ValueError("Состав можно изменить только до начала проверки")
            revision(job, data["team_revision"], "team_revision")
            selected = data["selection"]
            check_selection(db, job["config"], selected)
            db.execute(
                "UPDATE job SET selection=%s,reason='',team_revision=team_revision+1 WHERE id=%s",
                (dump(selected), ident),
            )
            record(
                db,
                "team",
                "Изменены назначения",
                project=job["project"],
                job=ident,
                data=dict(previous=job["selection"], selection=selected),
            )
        self.dispatch()
        return {"ok": True}

    def platform(self):
        with self.db() as db:
            people = roster(db)
            projects = [
                dict(p)
                for p in db.execute("""SELECT p.id,p.name,p.description,p.revision,p.created,
                      COUNT(j.id) AS total, SUM(CASE WHEN j.state IN ('queued','running','paused','cancelling') THEN 1 ELSE 0 END) AS active,
                      (SELECT COUNT(*) FROM issue i JOIN job r ON i.job=r.id WHERE r.project=p.id AND i.review='open') AS open
                      FROM project p LEFT JOIN job j ON j.project=p.id GROUP BY p.id ORDER BY p.seq""")
            ]
            pending = [
                dict(j)
                for j in db.execute("""SELECT id,title,state,project,reason,progress,total,hold,created,kind FROM job
                       WHERE state IN ('queued','running','paused','cancelling') ORDER BY seq""")
            ]
            return dict(
                agents=people,
                projects=projects,
                pending=pending,
                roles=ROLES_BY_ID,
                slots=POSITIONS,
                operations=[
                    dict(id=k, role=ROLES[i], action=ACTIONS[i], cost=COST[i]) for i, k in enumerate(STAGES)
                ],
            )

    def worker_details(self, ident):
        with self.db() as db:
            required(db, "worker", ident)
            profile = next(a for a in roster(db) if a["id"] == ident)
            tasks = [
                dict(r)
                for r in db.execute(
                    """SELECT j.id,j.title,j.state,j.project,j.created,j.finished,
                   p.name AS workspace,a.slot,a.steps,a.units,a.assigned,a.name FROM assignment a
                   JOIN job j ON j.id=a.job JOIN project p ON p.id=j.project
                   WHERE a.worker=%s ORDER BY a.id DESC LIMIT 100""",
                    (ident,),
                )
            ]
            return dict(profile=profile, tasks=tasks, events=logbook(db, worker=ident, limit=100))

    def events(self, project=None, **kwargs):
        with self.db() as db:
            return logbook(db, project=project, **kwargs)

    def issues(self, project=None, *, ident=None, before=None):
        sql = """SELECT i.*,j.title,j.created,j.project,j.kind,p.name AS workspace
               FROM issue i JOIN job j ON j.id=i.job JOIN project p ON j.project=p.id"""
        clauses, params = [], []
        for clause, value in (("i.id=%s", ident), ("j.project=%s", project), ("i.seq<%s", before)):
            if value is not None:
                clauses.append(clause)
                params.append(value)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.db() as db:
            rows = [r for r in db.execute(sql + where + " ORDER BY i.seq DESC LIMIT 1000", params)]
            if ident is not None:
                if not rows:
                    raise LookupError("Замечание не найдено")
                return rows[0]
            return rows

    def decide(self, ident, data):
        choice = data.get("review")
        note = data.get("note", "")
        if choice not in tuple(REVIEWS) or not isinstance(note, str) or len(note) > 1200:
            raise ValueError("Нужно решение и примечание до 1200 знаков")
        with self.db(write=True) as db:
            item = required(db, "issue", ident)
            revision(item, data.get("version"), "version")
            db.execute(
                "UPDATE issue SET review=%s,note=%s,version=version+1 WHERE id=%s",
                (choice, note.strip(), ident),
            )
            project = required(db, "job", item["job"])["project"]
            record(db, "review", item["card"] + " · " + REVIEWS[choice], job=item["job"], project=project)
            return {"id": ident, "version": item["version"] + 1}
