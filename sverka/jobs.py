"""One gateway owns the PostgreSQL run journal. Service workers are stateless except lab sessions."""

from __future__ import annotations

import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from .agents import BUDGET, MODES, POSITIONS
from .evaluation import row
from .fixture import SEED, Case, build, cases, digest, dump
from .registry import (
    BUSY,
    DEFAULT_PROJECT,
    Registry,
    add_issues,
    assign,
    check_selection,
    logbook,
    now,
    record,
    required,
    roster,
    setup,
    team_for,
    uid,
)
from .replay import pilot_choices
from .reports import REVIEWS, normalize
from .rules import catalog
from .services import ServiceError, call

BRIEF = "id,kind,title,created,state,progress,total,error,review,note,version,duration_ms,summary,project,reason,stepwise,hold,started,finished,parent,position"


class Suspended(Exception):
    """The last action is committed. Release the thread but retain the assignment."""


class Stopped(Exception):
    pass


def options(args):
    def integer(name, default, low, high):
        x = args.get(name, default)
        if type(x) is not int or not low <= x <= high:
            raise ValueError(f"{name} · целое от {low} до {high}")
        return x

    def select(name, default, valid):
        v = args.get(name, default)
        if type(v) is not str or v not in valid:
            raise ValueError(f"Недопустимый параметр {name}")
        return v

    kind = select("kind", "single", ("single", "series", "import"))
    if kind == "import":
        records = args.get("records")
        if not records or not isinstance(records, list) or len(records) > 1000:
            raise ValueError("В отчёте должно быть от 1 до 1000 записей")
        if any(
            not isinstance(x, dict) or set(x) - {"ref", "key", "expected", "observed", "witness"}
            for x in records
        ):
            raise ValueError("Допустимы поля key, ref, expected, observed, witness")
        normalize(records)
        return dict(kind=kind, records=records), f"Разбор отчёта · {len(records)} зап."
    opts = dict(
        kind=kind,
        budget=integer("budget", BUDGET, 1, 500),
        seed=integer("seed", SEED, 0, 2**31 - 1),
        policy=select("policy", "normal", ("normal", "off", "reverse", "static")),
    )
    if kind == "single":
        opts.update(
            family=integer("family", 2, 1, 20),
            pair=integer("pair", 2, 1, 100),
            changed=args.get("changed", True),
            mode=select("mode", "adaptive", MODES),
            engine=select("engine", "rules", ("rules", "gguf", "replay")),
            repeat=integer("repeat", 0, 0, 999),
        )
        if type(opts["changed"]) is not bool:
            raise ValueError("Выберите вариант")
        if opts["engine"] != "rules" and (opts["mode"] != "adaptive" or opts["policy"] != "normal"):
            raise ValueError("Для Mistral выберите адаптивный режим с исходными метками")
        if opts["engine"] == "replay" and (
            opts["seed"] != SEED or opts["repeat"] != 0 or opts["budget"] != BUDGET or opts["pair"] > 5
        ):
            raise ValueError(
                "Для записи пилота нужны пары 1–5, перестановка 0, бюджет 60 и начальное значение 25126"
            )
        family = catalog()[opts["family"] - 1]
        title = family["id"] + " · " + family["title"]
    else:
        opts.update(
            split=select("split", "all", ("all", "dev", "holdout")),
            pairs=integer("pairs", 5, 1, 10),
            repeats=integer("repeats", 1, 1, 5),
        )
        n = dict(all=20, dev=12, holdout=8)[opts["split"]] * 2 * opts["pairs"]
        title = f"Сравнение · {n} конф. × 5 режимов × {opts['repeats']}"
    if set(args) - set(opts):
        raise ValueError("Лишний параметр задания")
    return opts, title


def single(opts, tick, driver=None):
    c = Case(opts["family"], opts["pair"], opts["changed"], opts["seed"])
    packet = call("stand", "/open", dict(case=asdict(c), repeat=opts["repeat"]))
    try:
        tick(1, 4)
        code = call("source", "/inspect", dict(family=c.family))
        if code["symbols"][0]["name"] != packet["symbol"]:
            raise ValueError("Версии правила не совпадают")
        tick(2, 4)
        args = {k: opts[k] for k in ("engine", "mode", "repeat", "budget", "policy")}
        if opts["engine"] == "replay":
            args["decisions"] = pilot_choices(c.uid)
        request = dict(session=packet["session"], tickets=packet["tickets"], **args)
        if driver is None:
            outcome = call("agents", "/episode", request, timeout=300)
        else:
            stamp = digest((code["sha256"], packet["tickets"], packet["answer"]))
            outcome = driver(request, stamp)
        tick(3, 4)
        report = call("reports", "/process", dict(kind="single", key=packet["answer"], result=outcome))
        tick(4, 4)
        return dict(
            **outcome,
            case=c.uid,
            report=report,
            code=dict(
                symbol=packet["symbol"], offset=code["offset"], sha256=code["sha256"], source=code["source"]
            ),
            signals=len(packet["tickets"]),
        )
    finally:
        call("stand", "/close", dict(session=packet["session"]))


def compare(args):
    """A read-only, matched comparison using the live episode path for each arm."""
    if set(args) - {"family", "pair", "changed", "repeat", "budget"}:
        raise ValueError("Для сравнения выберите только параметры примера")
    cfg, title = options(dict(kind="single", **args))
    if cfg["pair"] > 5 or cfg["repeat"] > 4 or cfg["budget"] not in (36, 60, 96):
        raise ValueError("Сравнение доступно для пяти пар, пяти перестановок и бюджетов 36, 60, 96")
    arms = [(mode, "rules") for mode in MODES]
    if cfg["repeat"] == 0 and cfg["budget"] == BUDGET:
        arms.append(("adaptive", "replay"))
    trials = []
    first = None
    for mode, engine in arms:
        params = dict(cfg, mode=mode, engine=engine)
        result = single(params, lambda *_: None)
        report = result["report"]
        # The answer is delivered only after each run and never to the next arm.
        identity = (result["case"], result["code"]["sha256"], result["signals"], report["oracle"])
        if trials and identity != first:
            raise ServiceError("Условия запуска изменились. Повторите сравнение.")
        first = identity
        trials.append(
            dict(
                config=params,
                score=report["score"],
                fingerprint=report["fingerprint"],
                **{k: result[k] for k in ("used", "steps", "repeats", "reused", "stop", "log")},
            )
        )
    case, rule, signals, key = first
    return dict(title=title, case=case, rule=rule, signals=signals, oracle=key, trials=trials)


def batch(opts, tick, team=None, previous=None):
    rows = previous or []
    work = [
        (c, rep) for c in cases(opts["seed"], opts["pairs"], opts["split"]) for rep in range(opts["repeats"])
    ]
    total = len(work) * len(MODES)
    if len(rows) % len(MODES) or len(rows) > total:
        raise ValueError("Повреждена контрольная точка серии")
    tick(len(rows), total, rows, [])
    for start in range(len(rows) // len(MODES), len(work), 20):
        chunk = work[start : start + 20]
        sessions = [build(c, rep) for c, rep in chunk]
        res = call(
            "agents",
            "/chunk",
            dict(
                policy=opts["policy"],
                budget=opts["budget"],
                modes=list(MODES),
                team=team,
                items=[
                    dict(board=b.export(), repeat=n) for (_, n), (b, _) in zip(chunk, sessions, strict=True)
                ],
            ),
        )
        counts = []
        for (c, n), (_, labels), group in zip(chunk, sessions, res["results"], strict=True):
            for outcome in group:
                rows.append(row(c, n, outcome, labels))
                for agent in outcome["agents"]:
                    if "id" in agent:
                        extra = outcome["extra"] if agent["slot"] == "inspect" else 0
                        counts.append((agent["steps"], agent["units"] + extra, agent["id"]))
        tick(len(rows), total, rows, counts)
    stats = call("reports", "/process", dict(kind="series", rows=rows), timeout=90)
    return dict(report=stats, rows=rows)


class Journal(Registry):
    lanes = 2

    def __init__(self, dsn=None):
        from .database import Database

        self.storage = Database(dsn, setup)
        self.closing = False
        self.pool = ThreadPoolExecutor(max_workers=self.lanes, thread_name_prefix="lab")

    def db(self, *, write=False):
        return self.storage.transaction(write=write)

    def shutdown(self):
        self.closing = True
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.storage.close()

    def create(self, args, parent=None):
        data = dict(args)
        project = data.pop("project", DEFAULT_PROJECT)
        selection = data.pop("selection", {})
        stepwise = data.pop("stepwise", False)
        opts, title = options(data)
        if type(stepwise) is not bool or stepwise and opts["kind"] != "single":
            raise ValueError("По шагам доступна только одиночная проверка")
        ident = uid()
        with self.db(write=True) as db:
            required(db, "project", project)
            check_selection(db, opts, selection)
            if (
                db.execute(
                    "SELECT COUNT(*) FROM job WHERE state IN ('queued','running','paused','cancelling')"
                ).fetchone()["count"]
                >= 64
            ):
                raise ValueError("Очередь заполнена. Завершите одну из проверок.")
            db.execute(
                """INSERT INTO job(id,kind,title,created,state,config,project,selection,stepwise,parent)
                     VALUES(%s,%s,%s,%s,'queued',%s,%s,%s,%s,%s)""",
                (
                    ident,
                    opts["kind"],
                    title,
                    now(),
                    dump(opts),
                    project,
                    dump(selection),
                    stepwise,
                    parent,
                ),
            )
            record(
                db,
                "queued",
                "Повторная проверка в очереди" if parent else "Проверка в очереди",
                project=project,
                job=ident,
                data={"parent": parent} if parent else {},
            )
        self.dispatch()
        return {"id": ident}

    def repeat(self, ident):
        old = self.get(ident)
        return self.create(dict(old["config"], project=old["project"]), parent=ident)

    def dispatch(self):
        """Claim complete teams atomically. An unavailable role never blocks unrelated work."""
        if self.closing:
            return
        ready = []
        with self.db(write=True) as db:
            free = (
                self.lanes
                - db.execute("SELECT COUNT(*) FROM job WHERE state IN ('running','cancelling')").fetchone()[
                    "count"
                ]
            )
            rows = db.execute("""SELECT id,project,config,selection,started FROM job WHERE state='queued'
                               ORDER BY started IS NULL,seq""").fetchall()
            for item in rows:
                ident, project = item["id"], item["project"]
                if free <= 0:
                    db.execute("UPDATE job SET reason='Оба потока заняты' WHERE id=%s", (ident,))
                    continue
                team, reason = assign(db, ident, item["config"], item["selection"], roster(db))
                if reason:
                    db.execute("UPDATE job SET reason=%s WHERE id=%s", (reason, ident))
                    continue
                db.execute(
                    "UPDATE job SET state='running',reason='',started=COALESCE(started,%s) WHERE id=%s",
                    (now(), ident),
                )
                if item["started"] is None:
                    for member in team:
                        record(
                            db,
                            "assignment",
                            "Назначение · " + POSITIONS[member["slot"]],
                            job=ident,
                            worker=member["id"],
                            project=project,
                        )
                    record(db, "running", "Проверка начата", job=ident, project=project)
                ready.append(ident)
                free -= 1
        for ident in ready:
            if not self.closing:
                self.pool.submit(self.perform, ident)

    def control(self, ident, action):
        with self.db(write=True) as db:
            item = required(db, "job", ident)
            state = item["state"]
            if state not in BUSY or state == "cancelling":
                raise ValueError("Проверка уже завершена или отменяется")
            if action == "cancel":
                if state == "running":
                    db.execute("UPDATE job SET state='cancelling',hold=false WHERE id=%s", (ident,))
                    label = "Запрошена отмена"
                else:
                    db.execute(
                        """UPDATE job SET state='cancelled',reason='',hold=false,cursor=NULL,finished=%s
                                  WHERE id=%s""",
                        (now(), ident),
                    )
                    label = "Проверка отменена"
            elif (
                action == "pause"
                and item["kind"] != "import"
                and not item["hold"]
                and state in ("queued", "running")
            ):
                if state == "queued":
                    db.execute("UPDATE job SET state='paused',reason='' WHERE id=%s", (ident,))
                    label = "Очередь приостановлена для этой проверки"
                else:
                    db.execute("UPDATE job SET hold=true WHERE id=%s", (ident,))
                    label = "Пауза после текущего действия"
            elif state == "paused" and (action == "resume" or action == "step" and item["kind"] == "single"):
                db.execute(
                    "UPDATE job SET state='queued',stepwise=%s,hold=false WHERE id=%s",
                    (action == "step", ident),
                )
                label = "Следующий шаг" if action == "step" else "Проверка возобновлена"
            else:
                raise ValueError("Команда недоступна в текущем состоянии")
            record(db, action, label, job=ident, project=item["project"])
        self.dispatch()
        return {"ok": True}

    def cancel(self, ident):
        return self.control(ident, "cancel")

    def perform(self, ident):
        start = time.monotonic()
        result, info, error = {}, {}, ""
        try:
            with self.db() as db:
                job = required(db, "job", ident)
                team = [{k: a[k] for k in ("id", "slot", "role", "name")} for a in team_for(db, ident)]
            if job["state"] != "running":
                raise Stopped()
            opts = job["config"]
            driver = Execution(self, job, team)
            if opts["kind"] == "single":
                result = single(opts, driver.tick, driver.advance)
                info = dict(
                    mode=opts["mode"],
                    used=result["used"],
                    steps=result["steps"],
                    engine=opts["engine"],
                    score=result["report"]["score"],
                    changed=opts["changed"],
                )
            elif opts["kind"] == "import":
                r = call("reports", "/process", opts)
                result = {"report": r}
                info = dict(distinct=r["distinct"], counts=r["counts"])
            else:
                result = batch(opts, driver.chunk, team, driver.cursor.get("rows"))
                info = dict(rows=result["report"]["rows"], hit=result["report"]["modes"]["adaptive"]["hit"])
            status = "done"
        except Suspended:
            status = "paused"
        except Stopped:
            status = "cancelled"
        except Exception as exc:
            traceback.print_exc()
            status = "error"
            error = (
                str(exc) if isinstance(exc, (ValueError, ServiceError)) else "Не удалось выполнить задание"
            )
        encoded = dump(result) if status == "done" else None
        with self.db(write=True) as db:
            item = db.execute("SELECT state,project FROM job WHERE id=%s", (ident,)).fetchone()
            if item["state"] == "cancelling":
                status, error, encoded, info = "cancelled", "", None, {}
            db.execute(
                """UPDATE job SET state=%s,result=%s,error=%s,duration_ms=duration_ms+%s,summary=%s,hold=false,
                     cursor=CASE WHEN %s='paused' THEN cursor ELSE NULL END,
                     finished=CASE WHEN %s='paused' THEN NULL ELSE %s::timestamptz END,
                     progress=CASE WHEN %s='done' AND kind!='single' THEN total ELSE progress END
                     WHERE id=%s AND state IN ('running','cancelling')""",
                (
                    status,
                    encoded,
                    error,
                    int((time.monotonic() - start) * 1000),
                    dump(info),
                    status,
                    status,
                    now(),
                    status,
                    ident,
                ),
            )
            if status == "done":
                add_issues(db, ident, result)
            label = {
                "done": "Отчёт готов",
                "error": error,
                "cancelled": "Проверка отменена",
                "paused": "Проверка на паузе",
            }
            record(db, status, label[status], job=ident, project=item["project"])
        self.dispatch()

    def get(self, ident):
        with self.db() as db:
            job = required(db, "job", ident)
            job.pop("seq")
            job["team"] = team_for(db, ident)
            job["workspace"] = required(db, "project", job["project"])["name"]
            job["issues"] = [
                dict(i)
                for i in db.execute(
                    "SELECT id,card,status,review,note,version FROM issue WHERE job=%s ORDER BY seq",
                    (ident,),
                )
            ]
            job["events"] = logbook(db, job=ident, limit=60)
            cursor = job.pop("cursor")
            if job["kind"] == "single" and not job["result"]:
                if cursor:
                    job["live"] = cursor["state"]["log"]
                else:
                    job["live"] = [
                        r["data"]
                        for r in db.execute(
                            "SELECT data FROM event WHERE job=%s AND kind='step_result' ORDER BY seq",
                            (ident,),
                        )
                    ]
        return job

    def history(self, project=None):
        clause, params = (" WHERE project=%s", (project,)) if project else ("", ())
        with self.db() as db:
            return [
                r
                for r in db.execute(
                    f"SELECT {BRIEF} FROM job" + clause + " ORDER BY created DESC,seq DESC LIMIT 500",
                    params,
                )
            ]

    def review(self, ident, data):
        review, note, version = data.get("review"), data.get("note"), data.get("version")
        if (
            review not in tuple(REVIEWS)
            or not isinstance(note, str)
            or len(note) > 1200
            or type(version) is not int
        ):
            raise ValueError("Нужно решение и комментарий до 1200 знаков")
        with self.db(write=True) as db:
            n = db.execute(
                "UPDATE job SET review=%s,note=%s,version=version+1 WHERE id=%s AND state='done' AND version=%s",
                (review, note.strip(), ident, version),
            ).rowcount
            if not n:
                raise ValueError("Версия изменилась. Обновите отчёт.")
            record(
                db,
                "review",
                "Отчёт · " + REVIEWS[review],
                job=ident,
                project=required(db, "job", ident)["project"],
            )
        return {"ok": True, "version": version + 1}


class Execution:
    """Bounded service calls outside PostgreSQL transactions. Only trusted, local snapshots are resumed."""

    def __init__(self, journal, job, team):
        self.journal = journal
        self.ident = job["id"]
        self.project = job["project"]
        self.team = team
        self.actors = {POSITIONS[a["slot"]]: a["id"] for a in team}
        self.cursor = job["cursor"] or {}

    def running(self, db):
        r = db.execute("SELECT state,hold,stepwise FROM job WHERE id=%s", (self.ident,)).fetchone()
        if r["state"] != "running":
            raise Stopped()
        return r

    def tick(self, *_):
        with self.journal.db() as db:
            self.running(db)

    def advance(self, request, stamp):
        if self.cursor and self.cursor["stamp"] != stamp:
            raise ValueError("После паузы изменились данные или правило. Создайте новую проверку.")
        cursor = self.cursor.get("state")
        while True:
            result = call("agents", "/advance", dict(request, team=self.team, cursor=cursor), timeout=300)
            next_state = result.get("cursor")
            current = next_state or result
            log = current["log"]
            new_steps = len(log) - (len(cursor["log"]) if cursor else 0)
            if new_steps not in (0, 1) or (next_state and new_steps != 1):
                raise ServiceError("Нарушена последовательность действий")
            last = log[-1] if new_steps else None
            position = dict(
                steps=len(log),
                used=last["used"] if last else result["used"],
                role=current.get("next_role"),
                action=current.get("next_action"),
                card=last["key"] if last else None,
            )
            if next_state:
                # The UI only receives the next actor's card fields and counts, never labels or hidden views.
                lanes = next_state["lanes"]
                lane = lanes[next_state["counters"][0] % len(lanes)]
                position.update(
                    incoming=lane["packet"],
                    remaining=len(lane["queue"]),
                    known=len(lane["memory"]["closed"]),
                    ticket=lane["ticket"],
                )
            state = dump(dict(state=next_state, stamp=stamp)) if next_state else None
            with self.journal.db(write=True) as db:
                row = self.running(db)
                if last:
                    worker = self.actors[last["role"]]
                    db.execute(
                        "UPDATE assignment SET steps=steps+1,units=units+%s WHERE job=%s AND worker=%s",
                        (last["cost"], self.ident, worker),
                    )
                    record(
                        db,
                        "step_result",
                        last["action"] + " · " + last["key"],
                        project=self.project,
                        job=self.ident,
                        worker=worker,
                        data=last,
                    )
                db.execute(
                    "UPDATE job SET progress=%s,total=%s,cursor=%s,position=%s WHERE id=%s",
                    (position["used"], request["budget"], state, dump(position), self.ident),
                )
            if not next_state:
                return result
            if row["hold"] or row["stepwise"]:
                raise Suspended()
            cursor = next_state

    def chunk(self, n, total, rows, counts):
        # A series checkpoint is committed only at a chunk boundary.
        totals = {}
        for steps, cost, worker in counts:
            old = totals.get(worker, (0, 0))
            totals[worker] = (old[0] + steps, old[1] + cost)
        with self.journal.db(write=True) as db:
            row = self.running(db)
            pause = row["hold"] and n < total
            state = dump(dict(rows=rows)) if pause else None
            db.execute(
                "UPDATE job SET progress=%s,total=%s,cursor=%s WHERE id=%s", (n, total, state, self.ident)
            )
            db.cursor().executemany(
                "UPDATE assignment SET steps=steps+%s,units=units+%s WHERE job=%s AND worker=%s",
                [(steps, cost, self.ident, worker) for worker, (steps, cost) in totals.items()],
            )
            if totals:
                record(db, "batch", f"Обработано {n} из {total}", project=self.project, job=self.ident)
        if pause:
            raise Suspended()
