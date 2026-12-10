from __future__ import annotations

import csv
import json
import unittest
from pathlib import Path

from sverka.context import (
    ATTRS,
    calculate,
    grade,
    make_trace,
    play,
    static_fields,
    validate,
)
from sverka.services import private_handler

ROOT = Path(__file__).resolve().parents[1] / "benchmark/context"


class ContextTests(unittest.TestCase):
    def test_published_histories_and_decisions(self):
        histories, results, summary = calculate()
        self.assertEqual(
            histories, [json.loads(row) for row in (ROOT / "histories.jsonl").read_text().splitlines()]
        )
        self.assertEqual(len(histories), 900)
        self.assertEqual(len({h["key"] for h in histories}), 900)
        for h in histories:
            self.assertEqual(len(h["events"]), 15)
            self.assertEqual({key for event in h["events"] for key in event}, set(ATTRS))
            self.assertEqual(h["events"].count({}), 1)
        self.assertEqual(json.loads((ROOT / "summary.json").read_text()), summary)
        with (ROOT / "results.csv").open() as stream:
            self.assertEqual(
                list(csv.DictReader(stream)), [{k: str(v) for k, v in x.items()} for x in results]
            )
        for name in ["read", "static", "always"]:
            self.assertEqual(summary["modes"][name]["errors"], 0)
        self.assertGreater(summary["modes"]["revision"]["errors"], 0)
        self.assertLess(summary["modes"]["read"]["calls"], summary["modes"]["static"]["calls"])

    def test_rule_changes_its_own_dependencies(self):
        tr = make_trace(2, 2, 1)
        static = static_fields(2)
        steps = play(tr, static)
        self.assertEqual(steps[0]["fields"], ["locked", "member"])
        self.assertEqual(steps[5]["fields"], ["member"])
        self.assertEqual(steps[5]["field"], "member")
        locked = next(s for s in steps if s["field"] == "locked")
        self.assertTrue(locked["decisions"]["static"]["computed"])
        self.assertFalse(locked["decisions"]["read"]["computed"])
        report = grade(tr, steps)
        self.assertEqual(report["counts"]["read"], dict(calls=2, errors=0))
        self.assertEqual(report["counts"]["revision"]["errors"], 1)

    def test_component_contract_and_validation(self):
        params = dict(family=16, pair=2, index=1)
        tr = private_handler("stand")("/timeline", params)
        fields = private_handler("source")("/inspect", {"family": 16})["symbols"][0]["fields"]
        result = private_handler("agents")("/timeline", dict(trace=tr, fields=fields))
        self.assertTrue(all("expected" not in s for s in result["steps"]))
        out = private_handler("reports")("/timeline", dict(trace=tr, **result))
        self.assertEqual(out["counts"]["read"]["errors"], 0)
        for changes in (dict(pair=0), dict(index=9), dict(index=True), dict(url="custom"), dict(family=21)):
            with self.assertRaises(ValueError):
                validate({**params, **changes})
        with self.assertRaises(ValueError):
            grade(tr, list(reversed(result["steps"])))
