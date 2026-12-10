"""Supplementary experiment on cache validity. Only local, built-in toy rules.

A trace consists of an initial catalogue card and field changes. The observer
records fields read during evaluation. No analysis or execution of user code.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, fields
from pathlib import Path

from .audit import specification
from .benchmark import save, write_csv
from .fixture import Case, build, digest, dump, rng
from .inspector import inspect_request
from .rules import RULES, Card

VERSION = "sverka-context-1"
SCHEMES = {
    "always": "Без повторного использования",
    "id": "Только номер карточки",
    "revision": "Номер и редакция",
    "static": "Все поля правила",
    "read": "Фактически прочитанные поля",
}
ATTRS = tuple(f.name for f in fields(Card))


def validate(args):
    bounds = {"family": 20, "pair": 5, "index": 11}
    if set(args) != set(bounds) or not all(
        type(args[k]) is int and 1 <= args[k] <= high for k, high in bounds.items()
    ):
        raise ValueError("Ожидались семейство 1–20, пара 1–5 и номер карточки")
    if args["index"] > 6 + args["pair"]:
        raise ValueError("Такой карточки нет в выбранной паре")


def revision_value(field, state):
    v = state[field]
    if type(v) is bool:
        return not v
    if field in {"day", "revision"}:
        return v + 1
    if field == "expires":
        return max(0, v - 1)
    if field == "seen":
        return state["revision"]
    if field == "copies":
        return (v + 1) % 5
    if field == "kind":
        return {"обложка": "выпуск", "выпуск": "текст", "текст": "обложка"}[v]
    raise ValueError(field)


def make_trace(family, pair, index):
    opts = dict(family=family, pair=pair, index=index)
    validate(opts)
    # Start with raw objects only. Display values, noise and labels are immaterial.
    board, _ = build(Case(family, pair, False))
    objects = {entry.key: entry.card for entry in board._rows.values()}
    key = sorted(objects)[index - 1]
    initial = asdict(objects[key])
    order = list(ATTRS)
    draw = rng(VERSION, key)
    draw.shuffle(order)
    order.insert(draw.randrange(1, len(order) + 1), None)
    events = []
    state = initial.copy()
    for name in order:
        if name is None:
            events.append({})
        else:
            state[name] = revision_value(name, state)
            events.append({name: state[name]})
    return dict(**opts, key=key, initial=initial, events=events)


def snapshots(trace):
    state = trace["initial"].copy()
    yield (0, None, None, None, state.copy())
    for n, event in enumerate(trace["events"], 1):
        field = next(iter(event), None)
        before = state.get(field)
        state.update(event)
        yield n, field, before, state.get(field), state.copy()


class ObservedCard:
    """Track only attribute reads actually reached by the built-in policy."""

    def __init__(self, state):
        self._state = state
        self.read = set()

    def __getattr__(self, name):
        if name not in ATTRS:
            raise AttributeError(name)
        self.read.add(name)
        return self._state[name]


def play(trace, mentioned):
    """Agent side. No expected values are supplied."""
    rule = RULES[trace["family"] - 1]
    caches = {}
    steps = []
    for n, field, before, after, state in snapshots(trace):
        tick = {}
        for scheme in SCHEMES:
            mask, old = caches.get(scheme, (set(), None))
            compute = not n or scheme == "always" or (field in mask and before != after)
            value = old
            if compute:
                watched = ObservedCard(state)
                value = rule(watched)
                if type(value) is not bool:
                    raise TypeError("Логическое правило вернуло иной тип")
                mask = {
                    "always": set(),
                    "id": set(),
                    "revision": {"revision"},
                    "static": set(mentioned),
                    "read": watched.read,
                }[scheme]
                caches[scheme] = (mask, value)
            tick[scheme] = dict(value=value, computed=compute)
        steps.append(
            dict(
                n=n, field=field, before=before, after=after, decisions=tick, fields=sorted(caches["read"][0])
            )
        )
    return steps


def grade(trace, steps):
    """Report side. The second specification is evaluated after allocation."""
    counts = {scheme: dict(calls=0, errors=0) for scheme in SCHEMES}
    judged = []
    for step, (n, field, before, after, state) in zip(steps, snapshots(trace), strict=True):
        if (step["n"], step["field"], step["before"], step["after"]) != (n, field, before, after):
            raise ValueError("Нарушена последовательность событий")
        expected = specification(f"F{trace['family']:02}", state)
        for scheme in SCHEMES:
            d = step["decisions"][scheme]
            counts[scheme]["calls"] += int(d["computed"])
            counts[scheme]["errors"] += int(d["value"] is not expected)
        judged.append(dict(**step, expected=expected))
    return dict(key=trace["key"], initial=trace["initial"], steps=judged, counts=counts, schemes=SCHEMES)


def static_fields(family):
    return inspect_request({"family": family})["symbols"][0]["fields"]


def calculate():
    records, fixtures = [], []
    for family in range(1, 21):
        dependencies = static_fields(family)
        for pair in range(1, 6):
            for i in range(1, 7 + pair):
                tr = make_trace(family, pair, i)
                fixtures.append(tr)
                report = grade(tr, play(tr, dependencies))
                for scheme, totals in report["counts"].items():
                    records.append(
                        dict(
                            family=f"F{family:02}",
                            pair=pair,
                            index=i,
                            card=tr["key"],
                            scheme=scheme,
                            states=len(report["steps"]),
                            **totals,
                        )
                    )
    names = ("states", "calls", "errors")
    stats = {}
    for scheme in SCHEMES:
        selected = [r for r in records if r["scheme"] == scheme]
        stats[scheme] = {k: sum(r[k] for r in selected) for k in names}
        stats[scheme]["affected"] = sum(r["errors"] > 0 for r in selected)
    return (
        fixtures,
        records,
        dict(
            version=VERSION,
            histories=len(fixtures),
            per_card=len(ATTRS) + 2,
            modes=stats,
            schemes=SCHEMES,
            fixture_hash=digest(fixtures),
            results_hash=digest(records),
        ),
    )


def publish(out):
    out.mkdir(parents=True, exist_ok=True)
    fixtures, records, summary = calculate()
    save(out / "summary.json", summary)
    write_csv(out / "results.csv", records)
    (out / "histories.jsonl").write_text("".join(dump(s) + "\n" for s in fixtures), encoding="utf-8")
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    print(dump(publish(cli.parse_args().out)))
