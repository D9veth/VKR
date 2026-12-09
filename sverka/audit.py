"""Cross-check the exported case files against a second specification.

Only JSON and the Python standard library are used. No calls to the generator,
the simulation, the coordinator, the original rule functions or the scorer.
The second specification was written in the same project. This is a software
consistency check, not an external validation of the meaning of the tasks.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


def specification(family: str, card: dict) -> bool:
    # Field combinations refer to the unmodified state for each distinct card.
    d = card
    today = d["day"]
    expiry = d["expires"]
    current = d["revision"] == d["seen"]
    access = d["granted"]
    signed = d["consent"]
    user = d["member"]
    editor = d["editor"]
    author = d["owner"]
    free = not d["locked"]
    tag = d["marked"]
    stored = d["archived"]
    normal = not stored
    kind = d["kind"]
    n = d["copies"]
    reference = {
        "F01": author,
        "F02": all((user, free)),
        "F03": any((author, access)),
        "F04": today in range(expiry + 1) if access else False,
        "F05": current if editor else False,
        "F06": True if user else all((signed, access)),
        "F07": any((author, editor)) if free else False,
        "F08": (editor, author, signed) == (True, False, True),
        "F09": {0: False, 1: access}.get(n, True),
        "F10": author if today <= expiry else any((editor, author)),
        "F11": (tag, signed) == (False, True),
        "F12": True if normal else kind == "выпуск",
        "F13": d["seen"] <= d["revision"] - 2,
        "F14": kind == "текст" if not tag else all((kind == "текст", access, signed)),
        "F15": False if not free else ((stored and current) or (normal and tag)),
        "F16": {"текст": author and normal, "выпуск": signed and user, "обложка": not tag}[kind],
        "F17": (tag, stored) in {(False, True), (True, False)},
        "F18": False if n <= 1 else any((access and signed, access and editor, signed and editor)),
        "F19": normal and today in (expiry, expiry - 1, expiry - 2),
        "F20": tag if current else (editor and d["seen"] < d["revision"]),
    }
    return reference[family]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(root):
    def index(name):
        lines = (root / (name + ".jsonl")).read_text(encoding="utf-8").splitlines()
        values = {x["id"]: x for x in map(json.loads, lines)}
        require(len(lines) == len(values) and lines, "Пустой набор или повтор идентификатора")
        return values

    records, labels = index("cases"), index("oracle")
    require(records.keys() == labels.keys(), "Наборы идентификаторов различаются")
    families = {f["id"]: f for f in json.loads((root / "catalog.json").read_text(encoding="utf-8"))}
    pairs = {}
    for uid, record in records.items():
        truth = labels[uid]
        code = truth["family"]
        board = record["board"]
        require(
            families[code]["symbol"] == board["symbol"] and truth["split"] == families[code]["split"], uid
        )
        refs = {t["ref"] for t in board["tickets"]}
        require(len(refs) == truth["signals"] == len(board["tickets"]) and refs == set(board["rows"]), uid)
        cards = {}
        marks = {}
        delta = set()
        for ticket in board["tickets"]:
            item = board["rows"][ticket["ref"]]
            key = item["key"]
            require(cards.setdefault(key, item) == item, "Две версии одной карточки в " + uid)
            require(marks.setdefault(key, ticket["cue"]) == ticket["cue"], "Разные метки для " + key)
            if item["display"] is not specification(code, item["card"]):
                delta.add(key)
            require(not (item["stale"] and item["transient"]), uid)
        require(len(cards) == len(truth["keys"]) and set(cards) == set(truth["keys"]), uid)
        require(
            len(delta) <= 1 and sorted(delta) == truth["faults"], "Разметка не соответствует состоянию " + uid
        )
        for key in delta:
            require(not cards[key]["stale"] and not cards[key]["transient"], uid)
        pair = pairs.setdefault((code, truth["pair"]), {})
        require(bool(delta) not in pair, "Повтор стороны пары")
        pair[bool(delta)] = (board, cards, marks, delta)

    totals = Counter()
    for pair in pairs.values():
        require(set(pair) == {True, False}, "Неполная пара")
        pos, cards, marks, delta = pair[True]
        neg = pair[False][0]
        require(pos["tickets"] == neg["tickets"], "Не совпадают очереди")
        for ref, row in pos["rows"].items():
            control = neg["rows"][ref]
            expected = dict(
                control, display=(not control["display"]) if row["key"] in delta else control["display"]
            )
            require(expected == row, "Отличия вне изменённого значения")
        totals["distinct_cards"] += len(cards)
        totals["tickets"] += len(pos["tickets"])
        totals["aliases"] += len(pos["tickets"]) - len(cards)
        totals["transient"] += sum(item["transient"] for item in cards.values())
        totals["stale"] += sum(item["stale"] for item in cards.values())
        totals["target_" + marks[next(iter(delta))]] += 1
    return dict(
        cases=len(records), pairs=len(pairs), families=len({f for f, p in pairs}), once_per_pair=dict(totals)
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path, default=Path("benchmark/data"))
    cli.add_argument("--out", type=Path)
    opt = cli.parse_args()
    report = json.dumps(verify(opt.data), indent=2, ensure_ascii=False) + "\n"
    if opt.out:
        opt.out.parent.mkdir(exist_ok=True, parents=True)
        opt.out.write_text(report, encoding="utf-8")
    print(report, end="")
