import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sverka.agents import MODES, run
from sverka.benchmark import generate, series, validate
from sverka.evaluation import score, summarize
from sverka.fixture import Answer, Board, Case, build, cases, digest, parse_page
from sverka.inspector import analyze, inspect_request
from sverka.jobs import Journal, options
from sverka.reports import normalize, process
from tests.postgres import isolated_dsn

DATA = Path(__file__).resolve().parents[1] / "benchmark"


class CorpusTests(unittest.TestCase):
    def test_population(self):
        population = list(cases())
        self.assertEqual(len(population), 200)
        self.assertEqual(len({c.uid for c in population}), 200)
        self.assertEqual(sum(c.changed for c in population), 100)
        dev = {c.family for c in cases(split="dev")}
        hold = {c.family for c in cases(split="holdout")}
        self.assertFalse(dev & hold)
        self.assertEqual((len(dev), len(hold)), (12, 8))

    def test_single_intervention(self):
        for c in cases():
            if not c.changed:
                continue
            b, answer = build(c)
            ref, negative = build(Case(c.family, c.pair, False))
            self.assertEqual(b.tickets, ref.tickets)
            self.assertEqual(answer.keys, negative.keys)
            self.assertFalse(negative.faults)
            diff = set()
            for t in b.tickets:
                self.assertEqual(b.context(t.ref), ref.context(t.ref))
                self.assertEqual(b.expected(t.ref), ref.expected(t.ref))
                if b.page(t.ref) != ref.page(t.ref):
                    diff.add(b.context(t.ref)["key"])
                    self.assertNotEqual(b.confirm(t.ref), ref.confirm(t.ref))
            self.assertEqual(diff, set(answer.faults))

    def test_shuffle_only_changes_arrival(self):
        a, b = build(Case(3, 3, True), 0)
        c, d = build(Case(3, 3, True), 1)
        self.assertEqual(b, d)
        self.assertEqual(set(a.tickets), set(c.tickets))
        self.assertNotEqual(a.tickets, c.tickets)
        self.assertEqual(a.export()["rows"], c.export()["rows"])

    def test_bundled_corpus(self):
        self.assertEqual(validate(DATA / "data")["total"], 200)
        self.assertEqual(
            len({inspect_request({"family": k})["symbols"][0]["signature"] for k in range(1, 21)}), 20
        )

    def test_generate_and_tamper(self):
        with TemporaryDirectory() as td:
            out = Path(td)
            self.assertEqual(generate(out, 1000, 1)["total"], 40)
            self.assertEqual(validate(out)["seed"], 1000)
            (out / "oracle.jsonl").write_text("wrong")
            with self.assertRaises(ValueError):
                validate(out)

    def test_roundtrip(self):
        board, _ = build(Case(6, 1, True))
        copy = Board.restore(json.loads(json.dumps(board.export())))
        self.assertEqual(run(board), run(copy))

    def test_renderer_rejects_missing_marker(self):
        with self.assertRaises(ValueError):
            parse_page("<html></html>")
        self.assertFalse(parse_page('<output data-state="0">нет</output>'))

    def test_range(self):
        for bad in [(0, 1, True), (21, 1, False), (1, 0, False), (1, 2, "0"), (True, 1, False)]:
            with self.assertRaises(ValueError):
                Case(*bad)


class AgentTests(unittest.TestCase):
    def test_arithmetic_and_no_oracle(self):
        for c in cases(pairs=1):
            b, k = build(c)
            for m in MODES:
                r = run(b, m)
                self.assertNotIn("oracle", r)
                self.assertEqual(r["used"], sum(a["units"] for a in r["agents"]) + r["extra"])
                self.assertEqual(r["steps"], len(r["log"]))
                self.assertEqual(r["used"], sum(x["cost"] for x in r["log"]))
                self.assertEqual(r["repeats"], sum(x["repeat"] for x in r["log"]))
                self.assertLessEqual(r["used"], r["budget"])
                self.assertEqual(r["stop"] == "first", any(x.get("result") == "finding" for x in r["log"]))
                self.assertEqual(score(r, k)["tp"] + score(r, k)["fn"], int(c.changed))

    def test_tiny_budget(self):
        b, _ = build(Case(1, 2, True))
        for mode in MODES:
            r = run(b, mode, 1)
            self.assertEqual((r["used"], r["stop"]), (0, "budget"))

    def test_control_single_vs_shared(self):
        for c in cases(pairs=2):
            b, _ = build(c)
            a, t = run(b, "solo"), run(b, "shared")
            self.assertEqual(a["records"], t["records"])
            self.assertEqual(a["used"], t["used"])

    def test_memory_saves_cost(self):
        b, k = build(Case(2, 2, True))
        self.assertEqual([score(run(b, m), k)["tp"] for m in ("brief", "shared", "adaptive")], [0, 1, 1])
        self.assertGreater(run(b, "shared")["reused"], 0)
        self.assertEqual(run(b)["used"], 33)

    def test_model_only_gets_notification_features(self):
        seen = []

        class First:
            def choose(self, inbox, history):
                seen.append(set(vars(inbox[0])))
                return 0, {"calls": 1}

        b, _ = build(Case(1, 1, True))
        run(b, model=First())
        self.assertEqual(seen[0], {"ref", "cue", "bundle", "origin"})
        with self.assertRaises(ValueError):
            run(b, "shared", model=First())

    def test_grade_requires_matching_key(self):
        r = {
            "records": [dict(key="B", result="finding", expected=False, observed=True, witness=True)],
            "completed": 1,
        }
        s = score(r, Answer(("A",), ("A", "B"), 2))
        self.assertEqual((s["tp"], s["fp"], s["fn"]), (0, 1, 1))
        r["records"][0]["witness"] = False
        self.assertFalse(score(r, Answer(("B",), ("A", "B"), 2))["tp"])

    def test_missing_or_duplicate_pair(self):
        rows = series(pairs=1, repeats=1, split="holdout")
        with self.assertRaises(ValueError):
            summarize(rows[1:])
        with self.assertRaises(ValueError):
            summarize(rows + rows[:1])
        self.assertEqual(summarize(rows, samples=10)["rows"], 80)


class ServicesTests(unittest.TestCase):
    def test_report_grouping(self):
        r = dict(key="A", ref="R1", expected=True, observed=False, witness=False)
        out = normalize([r, r, dict(r, ref="R2", observed=True)])
        self.assertEqual(out["duplicates"], 1)
        self.assertEqual(out["counts"], {"conflict": 1})
        self.assertEqual(normalize([dict(r, witness=None)])["counts"], {"incomplete": 1})
        self.assertEqual(normalize([dict(r, witness=True)])["counts"], {"unstable": 1})

    def test_ast_never_executes(self):
        text = "raise ValueError('Never')\ndef f(x, y):\n    return x and True\ndef g(x, y):\n    return x and True\n"
        ast = analyze(text)
        self.assertEqual(ast["symbols"][0]["paths"], 2)
        self.assertEqual(len(ast["issues"]), 3)
        self.assertEqual(
            inspect_request({"before": text, "source": "def f(x): return x"})["difference"]["removed"], ["g"]
        )
        with self.assertRaises(ValueError):
            analyze("def bad(:")
        with self.assertRaises(ValueError):
            analyze("a" * 64001)

    def test_input_boundaries(self):
        for options_in in (
            {"mode": "abc"},
            {"changed": "нет"},
            {"budget": True},
            {"pairs": 1000, "kind": "series"},
            {"url": "invalid"},
            {"engine": "gguf", "mode": "solo"},
            {"kind": "import", "records": []},
        ):
            with self.assertRaises(ValueError):
                options(options_in)
        with self.assertRaises(ValueError):
            normalize([{"key": "B", "ref": "T", "expected": 1}])

    def test_journal_recovery(self):
        dsn = isolated_dsn(self)
        j = Journal(dsn)
        try:
            with self.assertRaisesRegex(RuntimeError, "уже открыт"):
                Journal(dsn)
            with j.db(write=True) as conn:
                conn.execute("""INSERT INTO job (id,kind,title,config,state)
                    VALUES ('x','single','F01','{}','running'), ('y','single','F02','{}','queued'),
                           ('z','single','F03','{}','cancelling')""")
        finally:
            j.shutdown()
        reopened = Journal(dsn)
        self.addCleanup(reopened.shutdown)
        self.assertEqual(reopened.get("x")["state"], "interrupted")
        self.assertEqual(reopened.get("y")["state"], "paused")
        self.assertEqual(reopened.get("z")["state"], "cancelled")

    def test_report_is_reproducible(self):
        b, k = build(Case(5, 2, False))
        x = run(b)
        r = process(dict(kind="single", result=x, key=dict(faults=k.faults, keys=k.keys, signals=k.signals)))
        self.assertEqual(r["fingerprint"], digest(x["log"]))


if __name__ == "__main__":
    unittest.main()
