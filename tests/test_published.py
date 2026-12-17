"""An independent check of the checked-in measurements, including a GGUF replay."""

import csv
import json
import unittest
from pathlib import Path

from sverka.agents import run
from sverka.benchmark import series
from sverka.evaluation import row, summarize
from sverka.fixture import build, cases, digest
from sverka.server import budget_results, label_results

ROOT = Path(__file__).resolve().parents[1] / "benchmark"


class RecordedChoices:
    def __init__(self, choices):
        self.choices = iter(choices)

    def choose(self, inbox, history):
        rec = next(self.choices)
        if len(inbox) != rec["size"]:
            raise AssertionError("Unexpected inbox length")
        code = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789".index(rec["answer"])
        return code, rec


class PublishedTests(unittest.TestCase):
    def test_charts_follow_the_selected_sample(self):
        summary = json.loads((ROOT / "results/summary.json").read_text())
        budgets = budget_results()
        for split in ("all", "dev", "holdout"):
            self.assertEqual(set(budgets[split]), {"36", "60", "96"})
            for mode in ("shared", "adaptive"):
                self.assertAlmostEqual(budgets[split]["60"][mode], summary[split]["modes"][mode]["hit"])
        self.assertAlmostEqual(budgets["all"]["36"]["shared"], 166 / 500)
        self.assertAlmostEqual(budgets["holdout"]["36"]["adaptive"], 100 / 200)
        labels = label_results()
        self.assertAlmostEqual(labels["original"]["both"], budgets["all"]["60"]["adaptive"])
        self.assertAlmostEqual(labels["rotated"]["queue"], labels["original"]["queue"])

    def test_recompute_5000(self):
        actual = series()
        with (ROOT / "results/episodes.csv").open() as f:
            saved = list(csv.DictReader(f))
        self.assertEqual(saved, [{k: str(v) for k, v in x.items()} for x in actual])
        expected = json.loads((ROOT / "results/summary.json").read_text())
        self.assertEqual(expected["all"], summarize(actual))
        for split in ("dev", "holdout"):
            self.assertEqual(expected[split], summarize([x for x in actual if x["split"] == split]))

    def test_replay_model_choices_without_model(self):
        base = ROOT / "mistral"
        episodes = [json.loads(line) for line in (base / "choices.jsonl").read_text().splitlines()]
        by_id = {c.uid: c for c in cases()}
        self.assertEqual(len(episodes), len(by_id))
        self.assertEqual({e["gguf"]["case"] for e in episodes}, set(by_id))
        calls = 0
        for e in episodes:
            c = by_id[e["gguf"]["case"]]
            b, a = build(c)
            model = RecordedChoices(e["choices"])
            report = run(b, model=model)
            self.assertIsNone(next(model.choices, None))
            self.assertEqual(e["refs"], [step["ref"] for step in report["log"] if step["stage"] == "inspect"])
            self.assertEqual(e["gguf"], dict(row(c, 0, report, a), mode="gguf"))
            for m in ("shared", "adaptive"):
                self.assertEqual(e[m], row(c, 0, run(b, m), a))
            calls += len(report["choices"])
        stats = json.loads((base / "summary.json").read_text())
        self.assertEqual(stats["generation"]["calls"], calls)
        self.assertEqual(
            stats["hash"], digest([e[m] for e in episodes for m in ("shared", "adaptive", "gguf")])
        )
