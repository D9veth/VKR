"""Registry, dispatch and persistence through the same JSON contracts as the five services."""

import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import Event
from unittest.mock import patch

from sverka.agents import MODES
from sverka.jobs import Journal, options, single
from sverka.reports import as_csv, as_md
from sverka.services import Stand
from tests.contracts import transport
from tests.postgres import isolated_dsn


def item(x):
    return {"id": x["id"], "revision": x["revision"]}


class PlatformTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.dsn = isolated_dsn(self)
        self.stand = Stand()
        self.send = transport(self.stand)
        for key in ("sverka.jobs.call", "sverka.services.call"):
            stack.enter_context(patch(key, self.send))
        self.j = Journal(self.dsn)
        self.addCleanup(lambda: self.j.shutdown())

    def wait(self, uid, state="done"):
        deadline = time.monotonic() + 15
        while True:
            job = self.j.get(uid)
            if job["state"] == state:
                return job
            if job["state"] in ("error", "interrupted") or time.monotonic() > deadline:
                self.fail(f"{job['state']} instead of {state}: {job['error']} {job['reason']}")
            time.sleep(0.005)

    def start(self, **params):
        return self.j.create(params)["id"]

    def profile(self, uid):
        return self.j.worker_details(uid)["profile"]

    def action(self, action, *agents, **extra):
        return self.j.change_workers(dict(action=action, items=[item(a) for a in agents], **extra))

    def test_resuming_one_of_two_paused_jobs_after_restart(self):
        current = self.start(stepwise=True)
        for n in range(1, 9):
            checkpoint = self.wait(current, "paused")
            self.assertEqual(len(checkpoint["live"]), n)
            if n < 8:
                self.j.control(current, "step")
        waiting = self.start(stepwise=True)
        self.assertEqual(self.j.get(waiting)["state"], "queued")
        self.j.control(waiting, "pause")
        self.j.shutdown()
        self.j = Journal(self.dsn)
        self.assertEqual(self.j.get(current)["live"], checkpoint["live"])
        self.j.control(current, "resume")
        done = self.wait(current)
        self.assertEqual(done["result"]["log"][:8], checkpoint["live"])
        self.assertEqual(len(done["result"]["log"]), 10)
        self.assertEqual(sum(member["steps"] for member in done["team"]), 10)
        self.assertEqual(sum(member["units"] for member in done["team"]), 33)
        idle = self.j.get(waiting)
        self.assertEqual((idle["state"], idle["team"], idle["live"]), ("paused", [], []))

    def test_replaced_dispatcher_cannot_write(self):
        with self.assertRaisesRegex(RuntimeError, "уже открыт"):
            Journal(self.dsn)
        self.j.storage.owner.close()
        self.assertTrue(self.j.storage.ready())
        self.j.storage.owner.close()
        successor = Journal(self.dsn)
        self.addCleanup(successor.shutdown)
        self.assertFalse(self.j.storage.ready())
        with self.assertRaisesRegex(RuntimeError, "передан другому"):
            self.j.change_project({"name": "Новый проект"})
        self.assertEqual(len(successor.platform()["projects"]), 1)
        self.assertTrue(successor.storage.ready())

    def test_checkpoint_exact_and_stable_names(self):
        for mode, engine in [(m, "rules") for m in MODES] + [("adaptive", "replay")]:
            with self.subTest(mode=mode, engine=engine):
                cfg = {"mode": mode, "engine": engine}
                unbound = single(options(cfg)[0], lambda *_: None)
                uid = self.start(stepwise=True, **cfg)
                job = self.wait(uid, "paused")
                self.assertEqual(len(job["live"]), 1)
                self.assertNotIn("cursor", job)
                self.assertEqual(job["progress"], job["live"][0]["used"])
                self.assertEqual(job["position"]["role"], unbound["log"][1]["role"])
                first = job["team"][0]
                self.j.shutdown()
                self.j = Journal(self.dsn)
                self.assertEqual(self.j.get(uid)["state"], "paused")
                self.action("rename", self.profile(first["id"]), name="Роль " + uid)
                self.j.control(uid, "step")
                self.assertEqual(len(self.wait(uid, "paused")["live"]), 2)
                self.j.control(uid, "resume")
                finished = self.wait(uid)
                for key in ("log", "choices", "records", "steps", "used", "report"):
                    self.assertEqual(finished["result"][key], unbound[key])
                self.assertEqual(sum(m["units"] for m in finished["team"]), unbound["used"])
                self.assertEqual(sum(m["steps"] for m in finished["team"]), unbound["steps"])
                self.assertEqual(finished["team"][0]["name"], first["name"])
                self.assertIn(first["name"], as_md(finished))
                self.assertIn(first["name"], as_csv(finished))
                events = [e for e in self.j.events(job=uid) if e["kind"] == "step_result"]
                self.assertEqual([e["data"] for e in reversed(events)], unbound["log"])
                self.assertFalse(self.stand.boards)

    def test_exclusive_assignment_and_project_separation(self):
        project = self.j.change_project({"name": "Контроль"})["id"]
        inspector = self.j.platform()["agents"][0]
        selection = dict(inspect=inspector["id"])
        first = self.start(stepwise=True, selection=selection)
        self.wait(first, "paused")
        self.action("pause", inspector)
        self.assertEqual(self.profile(inspector["id"])["status"], "draining")
        blocked = self.start(selection=selection, project=project)
        self.assertIn(inspector["name"], self.j.get(blocked)["reason"])
        self.assertFalse(self.j.get(blocked)["team"])
        solo = self.start(mode="solo", project=project)
        self.wait(solo)
        self.assertEqual(len(self.j.history("catalog")), 1)
        self.assertEqual(len(self.j.history(project)), 2)
        self.assertTrue(all(e["project"] == project for e in self.j.events(project)))
        self.j.control(first, "resume")
        self.wait(first)
        self.assertEqual(self.j.get(blocked)["state"], "queued")
        self.j.control(blocked, "pause")
        self.assertRaises(ValueError, self.action, "archive", self.profile(inspector["id"]))
        self.action("resume", self.profile(inspector["id"]))
        self.assertEqual(self.j.get(blocked)["state"], "paused")
        self.j.control(blocked, "resume")
        self.assertEqual(self.wait(blocked)["team"][0]["id"], inspector["id"])
        repeated = self.j.repeat(blocked)["id"]
        self.assertEqual(self.wait(repeated)["parent"], blocked)
        self.assertEqual(self.j.get(repeated)["project"], project)

    def test_atomic_lifecycle(self):
        a, b = self.j.platform()["agents"][:2]
        self.action("pause", b)
        self.assertRaises(ValueError, self.action, "pause", a, b)
        self.assertEqual(self.profile(a["id"])["state"], "enabled")
        self.assertRaises(ValueError, self.action, "pause", a, a)
        self.assertRaises(ValueError, self.action, "archive", a)
        self.assertRaises(ValueError, self.action, "rename", a, name=b["name"].upper())
        self.action("archive", self.profile(b["id"]))
        self.assertRaises(ValueError, self.start, selection={"plan": b["id"]})
        uid = self.start()
        self.assertEqual(self.j.get(uid)["state"], "queued")
        new = self.j.create_worker({"role": "plan", "name": "Rules-02"})["id"]
        self.assertIn(new, [x["id"] for x in self.wait(uid)["team"]])
        self.action("restore", self.profile(b["id"]))
        self.assertEqual(self.profile(b["id"])["state"], "paused")
        self.j.change_project({"name": "Рабочий", "revision": 0}, "catalog")
        self.assertRaises(ValueError, self.j.change_project, {"name": "Иное", "revision": 0}, "catalog")
        self.assertRaises(ValueError, self.j.change_project, {"name": "РАБОЧИЙ"})

    def test_concurrent_queue_and_release(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            jobs = list(pool.map(lambda _: self.start(stepwise=True), range(6)))
        paused = [r["id"] for r in self.j.history() if r["state"] in ("paused", "running")]
        self.assertEqual(len(paused), 1)
        self.wait(paused[0], "paused")
        self.assertEqual(sum(len(self.j.get(i)["team"]) for i in jobs), 4)
        for i in jobs:
            self.j.cancel(i)
        for i in jobs:
            self.wait(i, "cancelled")
        self.assertFalse(self.j.platform()["pending"])

    def test_observation_review_and_duplicates(self):
        entry = dict(ref="Q1", key="C-01", expected=True, observed=False, witness=False)
        uid = self.start(kind="import", records=[entry, entry, dict(entry, ref="Q2")])
        r = self.wait(uid)
        self.assertEqual(r["result"]["report"]["duplicates"], 1)
        self.assertEqual(len(self.j.issues("catalog")), 1)
        issue = r["issues"][0]["id"]
        by_id = self.j.issues(ident=issue)
        self.assertEqual(by_id["card"], "C-01")
        self.assertFalse(self.j.issues(before=by_id["seq"]))
        self.assertRaises(LookupError, self.j.issues, ident="missing")
        body = dict(review="check", note="Повтор", version=0)
        self.j.decide(issue, body)
        self.assertRaises(ValueError, self.j.decide, issue, body)
        self.j.review(uid, dict(review="accepted", note="В отчёт", version=0))
        job = self.j.get(uid)
        self.assertIn("Повтор", as_md(job))
        self.assertEqual(job["issues"][0]["review"], "check")
        self.assertEqual(job["review"], "accepted")
        self.assertEqual(r["result"], job["result"])
        self.assertFalse(job["team"])
        self.assertFalse(self.j.events(before=1))

    def test_pause_resume_chunk_and_cancel_inflight(self):
        entered, release = Event(), Event()

        def gated(peer, path, body, timeout=30):
            if peer == "agents" and path in ("/chunk", "/advance") and not entered.is_set():
                entered.set()
                if not release.wait(5):
                    raise AssertionError("test gate")
            return self.send(peer, path, body, timeout)

        with patch("sverka.jobs.call", gated):
            uid = self.start(kind="series", pairs=1, repeats=1)
            self.assertTrue(entered.wait(5))
            self.j.control(uid, "pause")
            release.set()
            paused = self.wait(uid, "paused")
            self.assertEqual(paused["progress"], 100)
            self.assertEqual(len(paused["team"]), 8)
            self.j.control(uid, "resume")
            completed = self.wait(uid)
            self.assertEqual(completed["progress"], 200)
            rows = completed["result"]["rows"]
            self.assertEqual(sum(a["units"] for a in completed["team"]), sum(r["used"] for r in rows))
            self.assertEqual(sum(a["steps"] for a in completed["team"]), sum(r["steps"] for r in rows))
            entered.clear()
            release.clear()
            uid = self.start()
            self.assertTrue(entered.wait(5))
            self.j.cancel(uid)
            self.assertEqual(self.j.get(uid)["state"], "cancelling")
            self.assertEqual(sum(a["status"] == "busy" for a in self.j.platform()["agents"]), 4)
            release.set()
            self.assertFalse(self.wait(uid, "cancelled")["result"])
            self.assertFalse(self.stand.boards)

    def test_validation_and_low_budget(self):
        a, *_, g = self.j.platform()["agents"]
        for bad in (
            dict(selection={"plan": a["id"]}),
            dict(stepwise="yes"),
            dict(kind="series", stepwise=True),
            dict(mode="parallel", selection={"general1": g["id"], "general2": g["id"]}),
        ):
            self.assertRaises(ValueError, self.start, **bad)
        tiny = self.wait(self.start(budget=1, stepwise=True))
        self.assertEqual(tiny["result"]["steps"], 0)
        self.assertEqual(tiny["progress"], 0)
        self.assertEqual(tiny["total"], 1)

    def test_reassign_only_waiting_jobs_and_move_worker(self):
        agent = self.j.platform()["agents"][0]
        self.action("pause", agent)
        agent = self.profile(agent["id"])
        job = self.start(selection={"inspect": agent["id"]}, stepwise=True)
        self.assertEqual(self.j.get(job)["state"], "queued")
        self.assertRaises(ValueError, self.action, "role", agent, role="plan")
        backup = self.j.create_worker({"role": "inspect", "name": "Резерв"})["id"]
        self.assertEqual(self.j.get(job)["state"], "queued")
        self.j.control(job, "pause")
        change = dict(selection={"inspect": backup}, team_revision=0)
        self.j.change_team(job, change)
        self.assertRaises(ValueError, self.j.change_team, job, change)
        self.action("role", agent, role="plan")
        self.assertEqual(self.profile(agent["id"])["role"], "plan")
        self.j.control(job, "step")
        paused = self.wait(job, "paused")
        self.assertEqual(paused["team"][0]["id"], backup)
        self.assertRaises(ValueError, self.j.change_team, job, dict(selection={}, team_revision=1))
        self.assertRaises(ValueError, self.action, "role", self.profile(backup), role="plan")
        self.j.control(job, "resume")
        first = self.wait(job)
        self.action("role", self.profile(backup), role="general")
        self.assertEqual(self.j.get(job)["team"], first["team"])
        self.assertEqual(first["team"][0]["role"], "inspect")

    def test_input_for_next_role_and_event_filters(self):
        uid = self.start(stepwise=True)
        for n in range(1, 10):
            job = self.wait(uid, "paused")
            self.assertEqual(len(job["live"]), n)
            last, position = job["live"][-1], job["position"]
            incoming = position["incoming"]
            if last.get("result"):
                self.assertEqual(incoming, {})
            else:
                self.assertEqual(
                    incoming,
                    {k: last[k] for k in ("key", "kind", "revision", "expected", "observed") if k in last},
                )
            if n == 8:
                self.assertIs(incoming["expected"], False)
                self.assertNotIn("observed", incoming)
            if n == 9:
                self.assertIs(incoming["observed"], True)
                self.assertNotIn("witness", incoming)
            self.j.control(uid, "step")
        self.wait(uid)
        self.assertEqual(len(self.j.events(kind="step_result", job=uid)), 10)
        before = self.j.events(kind="assignment")
        self.assertEqual(len(before), 4)
        self.assertEqual(len(self.j.events(kind="assignment", before=before[-2]["seq"])), 1)
        self.action("rename", self.profile(before[0]["worker"]), name="Новое имя")
        self.assertEqual(self.j.events(kind="assignment")[0]["agent"], before[0]["agent"])
