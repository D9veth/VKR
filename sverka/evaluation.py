"""Private evaluation, independent of the selectors. All rates are fractions."""

from __future__ import annotations

from collections import defaultdict
from math import fsum
from random import Random
from statistics import fmean

from .agents import MODES
from .fixture import Answer, digest


def score(result, label: Answer):
    # A claim must be grounded in the two matching reads of the same key.
    claims = {
        e["key"]
        for e in result["records"]
        if e["result"] == "finding"
        and type(e.get("observed")) is bool
        and type(e.get("expected")) is bool
        and e["observed"] is e.get("witness")
        and e["observed"] != e["expected"]
    }
    gold = set(label.faults)
    return dict(
        positive=int(bool(gold)),
        tp=len(claims & gold),
        fp=len(claims - gold),
        fn=len(gold - claims),
        success=int(bool(claims & gold)),
        false_control=int(not gold and bool(claims)),
        coverage=result["completed"] / len(label.keys),
    )


def row(case, repeat, result, answer):
    return dict(
        case=case.uid,
        family=case.family_id,
        split=case.split,
        pair=case.pair,
        repeat=repeat,
        mode=result["mode"],
        cap=result["budget"],
        policy=result["cue_policy"],
        used=result["used"],
        steps=result["steps"],
        repeats=result["repeats"],
        reused=result["reused"],
        completed=result["completed"],
        stop=result["stop"],
        **score(result, answer),
    )


def ratio(a, b):
    return a / b if b else None


def aggregate(rows):
    if not rows:
        raise ValueError("Нет результатов")

    def total(k):
        if k == "coverage":
            # Float sum changed in CPython 3.12. Keep stored results portable.
            return fsum(r[k] for r in rows)
        return sum(r[k] for r in rows)

    pos = total("positive")
    return dict(
        n=len(rows),
        positives=pos,
        negatives=len(rows) - pos,
        hits=total("success"),
        controls=total("false_control"),
        tp=total("tp"),
        fp=total("fp"),
        fn=total("fn"),
        hit=ratio(total("success"), pos),
        fpr=ratio(total("false_control"), len(rows) - pos),
        precision=ratio(total("tp"), total("tp") + total("fp")),
        recall=ratio(total("tp"), total("tp") + total("fn")),
        **{k: total(k) / len(rows) for k in ("used", "steps", "repeats", "reused", "coverage")},
    )


def by_mode(rows):
    return {
        m: aggregate([r for r in rows if r["mode"] == m]) for m in MODES if any(r["mode"] == m for r in rows)
    }


def ci(deltas, samples=10000):
    """Percentile paired cluster bootstrap. One observation per family."""
    n = len(deltas)
    if n < 2:
        return None
    rnd = Random(251)
    draws = sorted(fsum(rnd.choices(deltas, k=n)) / n for _ in range(samples))
    return [draws[int(0.025 * samples)], draws[int(0.975 * samples) - 1]]


def summarize(rows, samples=10000):
    families = defaultdict(list)
    for r in rows:
        families[r["family"]].append(r)
    if not rows:
        raise ValueError("Пустая выборка")
    paired = [(r["case"], r["repeat"], r["mode"]) for r in rows]
    if len(set(paired)) != len(rows) or len({(r["cap"], r["policy"]) for r in rows}) != 1:
        raise ValueError("Повтор записи или смешаны разные серии")
    if len(set((a, b) for a, b, _ in paired)) * len(MODES) != len(rows):
        raise ValueError("Для сравнения нужны все режимы")
    grouped = {f: by_mode(batch) for f, batch in sorted(families.items())}
    base = by_mode(rows)
    for name in MODES:
        # Precision is explicitly micro-averaged; the other rates are macro.
        for k in ("hit", "fpr", "recall", "used", "repeats", "reused", "steps", "coverage"):
            vals = [v[name][k] for v in grouped.values() if v[name][k] is not None]
            base[name][k] = fmean(vals) if vals else None
    effects = {}
    for p, q in (("brief", "shared"), ("shared", "adaptive"), ("solo", "parallel"), ("solo", "shared")):
        stats = {}
        for k in ("hit", "used", "repeats", "fpr", "coverage"):
            ds = [m[q][k] - m[p][k] for m in grouped.values() if m[q][k] is not None and m[p][k] is not None]
            if ds:
                stats[k] = {
                    "delta": fmean(ds),
                    "interval": ci(ds, samples) if samples else None,
                    "higher": sum(x > 0 for x in ds),
                    "lower": sum(x < 0 for x in ds),
                }
        effects[p + "__" + q] = stats
    return {
        "modes": base,
        "families": grouped,
        "effects": effects,
        "rows": len(rows),
        "hash": digest(rows),
        "bootstrap": samples,
    }
