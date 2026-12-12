"""Exhaustive offline cross-check of the web handlers against published tables.

The transport is replaced by a JSON round trip in the same process. This tests
the service interfaces, while browser.cjs separately tests the actual HTTP path.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from sverka.context import SCHEMES
from sverka.fixture import cases
from sverka.jobs import compare
from sverka.services import PORTS, Stand, private_handler

BASE = Path(__file__).resolve().parents[1] / "benchmark"


def rows(name):
    with (BASE / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def transport(stand):
    handlers = {name: private_handler(name) for name in PORTS if name not in ("web", "stand")}
    handlers["stand"] = stand.handle

    def send(peer, path, body, timeout=30):
        data = json.loads(json.dumps(body, ensure_ascii=False))
        if peer == "agents" and path in ("/episode", "/advance"):
            require(
                not {"oracle", "answer", "changed", "case", "key", "seed"}.intersection(data),
                "В запросе к агентам появились закрытые поля",
            )
            for ticket in data["tickets"]:
                require(set(ticket) == {"ref", "cue", "origin", "bundle"}, "Неверные поля сообщения")
        response = handlers[peer](path, data)
        return json.loads(json.dumps(response, ensure_ascii=False))

    return send


def episodes(send, stand):
    source = rows("results/episodes.csv")
    source.extend(r for r in rows("mistral/episodes.csv") if r["mode"] == "gguf")
    records = {(r["case"], int(r["repeat"]), r["mode"]): r for r in source}
    require(len(records) == len(source) == 5200, "Дубликаты или пропуски в исходных данных")
    with patch("sverka.jobs.call", send), patch("sverka.services.call", send):
        for case in cases():
            for rep in range(5):
                result = compare(
                    dict(family=case.family, pair=case.pair, changed=case.changed, repeat=rep, budget=60)
                )
                require(result["case"] == case.uid, "Поменялась конфигурация")
                for trial in result["trials"]:
                    recorded = trial["config"]["engine"] == "replay"
                    mode = "gguf" if recorded else trial["config"]["mode"]
                    key = (case.uid, rep, mode)
                    require(key in records, f"Непредусмотренный запуск {key}")
                    data = records.pop(key)
                    for field in ("used", "reused", "steps", "stop", "repeats"):
                        require(str(trial[field]) == data[field], f"Расхождение {key} {field}")
                    for field, value in trial["score"].items():
                        require(str(value) == data[field], f"Отличается оценка {key} {field}")
                    require(sum(step["cost"] for step in trial["log"]) == int(data["used"]), f"Затраты {key}")
                    require(len(trial["log"]) == int(data["steps"]), f"Число шагов {key}")
                require(not stand.boards, "После сравнения остались открытые сеансы")
    require(not records, "Не все эпизоды проверены")
    print(f"Оценки, шаги и затраты совпали для {len(source)} эпизодов.", flush=True)


def histories(send):
    source = rows("context/results.csv")
    records = {(r["family"], int(r["pair"]), int(r["index"]), r["scheme"]): r for r in source}
    require(len(records) == len(source) == 4500, "Проверьте исходные истории")
    checks = Counter()
    for family in range(1, 21):
        rule = send("source", "/inspect", dict(family=family))["symbols"][0]
        for pair in range(1, 6):
            for index in range(1, pair + 7):
                trace = send("stand", "/timeline", dict(family=family, pair=pair, index=index))
                work = send("agents", "/timeline", dict(trace=trace, fields=rule["fields"]))
                report = send("reports", "/timeline", dict(trace=trace, steps=work["steps"]))
                for step in report["steps"]:
                    for scheme, item in step["decisions"].items():
                        if scheme in ("read", "static", "always"):
                            require(
                                item["value"] == step["expected"],
                                f"Неверное значение {trace['key']} {scheme}",
                            )
                        checks[scheme] += 1
                for name, counts in report["counts"].items():
                    key = (f"F{family:02}", pair, index, name)
                    data = records.pop(key)
                    require(
                        all(str(val) == data[field] for field, val in counts.items()), f"Итоги истории {key}"
                    )
                    require(data["card"] == trace["key"], f"Неверная карточка {key}")
    require(not records and checks == Counter({k: 14400 for k in SCHEMES}), "Не все состояния проверены")
    print(f"Данные о пересчётах совпали для {len(SCHEMES)} способов по 14 400 состояний.")


if __name__ == "__main__":
    lab = Stand()
    call = transport(lab)
    episodes(call, lab)
    histories(call)
