from __future__ import annotations

import unittest
from unittest.mock import patch

from sverka.jobs import compare
from sverka.services import PORTS, private_handler


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.stubs = {name: private_handler(name) for name in PORTS if name != "web"}
        self.forwarded = []

        def send(service, path, body, **kwargs):
            if service == "agents":
                self.forwarded.append(body)
            return self.stubs[service](path, body)

        for module in ("sverka.services.call", "sverka.jobs.call"):
            self.enterContext(patch(module, send))

    def test_paper_example(self):
        study = compare({})
        self.assertEqual(list(study["oracle"]), ["D33B65E"])
        self.assertEqual(len(study["trials"]), 6)
        brief, shared, adaptive, replay = study["trials"][2:]
        self.assertEqual([x["used"] for x in (brief, shared, adaptive, replay)], [59, 57, 33, 13])
        self.assertEqual([x["score"]["tp"] for x in (brief, shared, adaptive, replay)], [0, 1, 1, 1])
        for record in study["trials"]:
            self.assertEqual(record["used"], sum(s["cost"] for s in record["log"]))
            self.assertEqual(record["steps"], len(record["log"]))
        self.assertEqual(len({x["session"] for x in self.forwarded}), 6)
        self.assertTrue(all(not ({"key", "oracle", "answer", "changed"} & x.keys()) for x in self.forwarded))
        self.assertTrue(all(x["tickets"] == self.forwarded[0]["tickets"] for x in self.forwarded))

    def test_available_arms(self):
        for cfg in ({"budget": 36}, {"budget": 96}, {"repeat": 2}):
            study = compare(dict(changed=False, **cfg))
            self.assertEqual(len(study["trials"]), 5)
            self.assertFalse(study["oracle"])
            self.assertFalse(any(t["score"]["positive"] for t in study["trials"]))

    def test_limits(self):
        for bad in (
            {"pair": 6},
            {"budget": 2},
            {"repeat": -1},
            {"repeat": 5},
            {"seed": 1},
            {"changed": 0},
            {"mode": "solo"},
            {"engine": "gguf"},
        ):
            with self.assertRaises(ValueError):
                compare(bad)
        self.assertFalse(self.forwarded)
