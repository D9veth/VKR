from __future__ import annotations

import csv
import json
import shutil
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from sverka import ablation, audit, diagnose
from sverka.agents import MODES, run
from sverka.fixture import Case, build, cases, digest
from sverka.inspector import inspect_request
from sverka.jobs import options
from sverka.replay import Recorded, pilot_choices
from sverka.reports import normalize

ROOT = Path(__file__).resolve().parents[1] / "benchmark"


class ControlTests(unittest.TestCase):
    def test_second_specification(self):
        actual = audit.verify(ROOT / "data")
        self.assertEqual(actual, json.loads((ROOT / "results/audit.json").read_text()))
        self.assertEqual(actual["once_per_pair"]["aliases"], 510)

    def test_second_specification_rejects_bad_label(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            shutil.copytree(ROOT / "data", root, dirs_exist_ok=True)
            file = root / "oracle.jsonl"
            lines = file.read_text().splitlines()
            first = json.loads(lines[0])
            first["faults"] = []
            lines[0] = json.dumps(first)
            file.write_text("\n".join(lines))
            with self.assertRaises(ValueError):
                audit.verify(root)

    def test_rotation_keeps_every_alias_and_balances_every_card(self):
        for family in range(1, 21):
            b, key = build(Case(family, family % 5 + 1, True), 2)
            counter = {k: Counter() for k in key.keys}
            variants = list(ablation.rotations(b))
            self.assertEqual(variants[0].export(), b.export())
            for variant in variants:
                observed = {}
                self.assertEqual(variant._rows, b._rows)
                for t, old in zip(variant.tickets, b.tickets, strict=True):
                    self.assertEqual((t.ref, t.origin, t.bundle), (old.ref, old.origin, old.bundle))
                    card = variant.context(t.ref)["key"]
                    self.assertEqual(observed.setdefault(card, t.cue), t.cue)
                for k, mark in observed.items():
                    counter[k][mark] += 1
            self.assertTrue(all(c == counter[key.keys[0]] for c in counter.values()))
            self.assertEqual(len(variants), len(key.keys))

    def test_control_statistics_exact(self):
        rows, calls = ablation.calculate()
        config = json.loads((ROOT / "ablation/settings.json").read_text())
        self.assertEqual(calls, config["calls"])
        self.assertEqual(digest(rows), config["hash"])
        for name, items in [("observations", rows), ("summary", ablation.summary(rows))]:
            with (ROOT / ("ablation/" + name + ".csv")).open() as stream:
                self.assertEqual(
                    list(csv.DictReader(stream)), [{k: str(v) for k, v in x.items()} for x in items]
                )
        for arm in ("history", "queue"):
            by_arm = [r for r in ablation.summary(rows) if r["arm"] == arm]
            self.assertEqual(by_arm[0]["hit"], by_arm[1]["hit"])

    def test_causes_account_for_every_episode(self):
        rows = diagnose.calculate()
        totals = diagnose.aggregate(rows)
        self.assertEqual(len(rows), 2500)
        self.assertEqual({s["mode"] for s in totals}, set(MODES))
        report = json.loads((ROOT / "results/summary.json").read_text())["all"]["modes"]
        for r in totals:
            s = report[r["mode"]]
            self.assertEqual(sum(r[k] for k in diagnose.OUTCOMES), s["positives"])
            self.assertEqual((r["hit"], r["other_key"]), (s["tp"], s["fp"] - s["controls"]))
        for name, items in [("causes", rows), ("by_stage", totals)]:
            with (ROOT / ("results/" + name + ".csv")).open() as stream:
                self.assertEqual(
                    list(csv.DictReader(stream)), [{k: str(v) for k, v in x.items()} for x in items]
                )

    def test_memory_and_order_reference_case(self):
        b, _ = build(Case(2, 2, True))
        brief, shared, adaptive = [run(b, m) for m in ("brief", "shared", "adaptive")]
        self.assertEqual([r["used"] for r in (brief, shared, adaptive)], [59, 57, 33])
        self.assertEqual([r["steps"] for r in (brief, shared, adaptive)], [20, 20, 10])
        self.assertEqual(shared["log"][13]["result"], "reuse")
        self.assertEqual(shared["log"][16]["key"], "D33B65E")
        self.assertEqual(adaptive["log"][6]["key"], "D33B65E")
        self.assertEqual(adaptive["records"][-1]["witness"], True)

    def test_replay_gateway_sends_only_saved_choices(self):
        with (ROOT / "mistral/choices.jsonl").open(encoding="utf-8") as stream:
            observations = {rec["gguf"]["case"]: rec for rec in map(json.loads, stream)}
        for config in cases():
            board, _ = build(config)
            trace = pilot_choices(config.uid)
            self.assertTrue(all(set(t) == {"choice", "ref"} for t in trace))
            replay = Recorded(trace)
            r = run(board, model=replay)
            replay.finish()
            self.assertEqual(r["choices"], observations[config.uid]["choices"])
            self.assertEqual(
                [e["ref"] for e in r["log"] if e["stage"] == "inspect"], observations[config.uid]["refs"]
            )

    def test_changed_inbox_rejected(self):
        case = Case(1, 1, True)
        b, _ = build(case)
        trail = pilot_choices(case.uid)
        trail[0]["ref"] = "changed"
        with self.assertRaises(ValueError):
            run(b, model=Recorded(trail))
        for args in (
            {"mode": "shared"},
            {"budget": 90},
            {"seed": 1},
            {"policy": "static"},
            {"repeat": 1},
            {"pair": 6},
        ):
            with self.assertRaises(ValueError):
                options({"engine": "replay", **args})

    def test_import_detects_disagreement_inside_status(self):
        a = dict(key="record", ref="a", expected=True, observed=True)
        b = dict(key="record", ref="b", expected=False, observed=False)
        self.assertEqual(normalize([a, b])["counts"], {"conflict": 1})
        with self.assertRaises(ValueError):
            normalize([a, dict(a, key="other")])

    def test_diff_local_methods_and_argument_change(self):
        old = "class A:\n  def show(self, x=2): return x\nclass B:\n  def show(self, x): return x"
        new = old.replace("x=2", "x=5").replace(" x): return x", " x): return 1")
        delta = inspect_request(dict(before=old, source=new))["difference"]
        self.assertEqual(delta["interface"], ["A.show"])
        self.assertEqual(delta["modified"], ["B.show"])
        self.assertEqual(len(inspect_request(dict(source="def a(): pass\ndef a(): pass"))["symbols"]), 2)
