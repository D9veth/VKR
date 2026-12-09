"""Report processor. Re-evaluates episode claims and merges observations by key."""

from __future__ import annotations

import csv
import io
import re
from collections import Counter

from .agents import MODES, POSITIONS
from .evaluation import score, summarize
from .fixture import Answer, digest

LABELS = {
    "match": "Совпадение",
    "unstable": "Нестабильно",
    "finding": "Расхождение",
    "reuse": "Из памяти",
    "incomplete": "Не завершено",
    "conflict": "Конфликт данных",
}
REVIEWS = {"open": "Без решения", "accepted": "Принят", "check": "Нужна проверка", "rejected": "Отклонён"}


def normalize(records):
    if not isinstance(records, list) or len(records) > 1000:
        raise ValueError("До 1000 записей за один раз")
    merged, seen, owners = {}, set(), {}
    for rec in records:
        if not isinstance(rec, dict):
            raise ValueError("Ожидался объект записи")
        key, ref = rec.get("key"), rec.get("ref")
        if not all(
            isinstance(s, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", s) for s in (key, ref)
        ):
            raise ValueError("Для key и ref нужны короткие символьные идентификаторы")
        if owners.setdefault(ref, key) != key:
            raise ValueError("Одному ref не могут соответствовать разные карточки")
        expect, actual, witness = (rec.get(k) for k in ("expected", "observed", "witness"))
        if any(x is not None and type(x) is not bool for x in (expect, actual, witness)):
            raise ValueError("Наблюдения должны быть логическими значениями")
        if rec.get("result") == "reuse":
            state = "reuse"
        elif expect is None or actual is None:
            state = "incomplete"
        elif expect == actual:
            state = "match"
        elif witness is None:
            state = "incomplete"
        elif witness != actual:
            state = "unstable"
        else:
            state = "finding"
        sig = (key, ref, expect, actual, witness, state)
        if sig in seen:
            continue
        seen.add(sig)
        item = merged.setdefault(key, dict(key=key, status="incomplete", refs=[], observations=[], reuse=0))
        if ref not in item["refs"]:
            item["refs"].append(ref)
        if state == "reuse":
            item["reuse"] += 1
            continue
        if any(
            old[field] is not None and value is not None and old[field] != value
            for old in item["observations"]
            for field, value in (("expected", expect), ("observed", actual), ("witness", witness))
        ):
            item["status"] = "conflict"
        elif state != "incomplete":
            if item["status"] in ("incomplete", state):
                item["status"] = state
            else:
                item["status"] = "conflict"
        item["observations"].append(
            dict(ref=ref, expected=expect, observed=actual, witness=witness, result=state)
        )
    order = ["conflict", "finding", "unstable", "incomplete", "match"]
    groups = sorted(merged.values(), key=lambda x: order.index(x["status"]))
    return dict(
        groups=groups,
        counts=dict(Counter(x["status"] for x in groups)),
        distinct=len(groups),
        input=len(records),
        duplicates=len(records) - len(seen),
    )


def process(data):
    kind = data.get("kind")
    if kind == "import":
        return normalize(data["records"])
    if kind == "single":
        result = data["result"]
        answer = Answer(**data["key"])
        return dict(
            **normalize(result["records"]),
            score=score(result, answer),
            oracle=answer.faults,
            fingerprint=digest(result["log"]),
        )
    if kind == "series":
        return summarize(data["rows"], samples=1000)
    raise ValueError("Неизвестный тип отчёта")


def as_csv(item):
    result = item["result"]
    rows = result.get("rows", result.get("log"))
    if rows is None:
        rows = [
            dict(key=g["key"], status=g["status"], events=len(g["refs"]), reused=g["reuse"])
            for g in result["report"]["groups"]
        ]
    if item.get("team") and item["kind"] == "single":
        agents = {POSITIONS[a["slot"]]: a["name"] for a in item["team"]}
        rows = [dict(r, agent=agents[r["role"]]) for r in rows]
    buf = io.StringIO()
    if rows:
        names = list(dict.fromkeys(k for row in rows for k in row))
        w = csv.DictWriter(buf, names, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return buf.getvalue()


def as_md(item):
    result = item["result"]
    r = result["report"]
    lines = [
        "# Сверка. " + item["title"],
        "",
        f"Запуск {item['id']}, {item['created']}.",
        f"Решение по отчёту. {REVIEWS[item['review']]}",
        "",
    ]
    if item.get("workspace"):
        lines.extend([f"Проект «{item['workspace']}»", ""])
    if item.get("team"):
        lines.extend(["| Агент | Роль | Шаги | Затраты с учётом выбора |", "|---|---|---:|---:|"])
        for member in item["team"]:
            lines.append(
                f"| {member['name']} | {POSITIONS[member['slot']]} | {member['steps']} | {member['units']} |"
            )
        lines.append("")
    if item.get("issues"):
        lines.extend(["## Решения по замечаниям", ""])
        for issue in item["issues"]:
            lines.append(f"- {issue['card']} · {REVIEWS[issue['review']]}")
            if issue["note"]:
                lines.extend(["", "\n".join("      " + s for s in issue["note"].splitlines()), ""])
        lines.append("")
    if item.get("note"):
        # An indented literal block keeps human input out of markdown markup.
        lines.extend(["Комментарий", "", "\n".join("    " + s for s in item["note"].splitlines()), ""])
    if item["kind"] == "single":
        outcome = r["score"]
        options = item["config"]
        lines.extend(
            [
                f"Семейство F{options['family']:02}. Пара {options['pair']}. Начальное значение {options['seed']}. Перестановка {options['repeat']}.",
                f"Страница {'с изменением' if options['changed'] else 'контрольная'}. Режим «{MODES[result['mode']]}».",
                f"Затраты {result['used']} из {result['budget']}. Шагов {result['steps']}. Повторов {result['repeats']}.",
                f"Верные заявки {outcome['tp']}. Ложные {outcome['fp']}. Пропуски {outcome['fn']}.",
                f"Заявки оцениваются по эталонному ключу. Охват карточек {outcome['coverage']:.1%}.",
                "",
                f"Функция {result['code']['symbol']}, строка {result['code']['offset']} в sverka/rules.py.",
                f"Отпечаток журнала {r['fingerprint']}.",
                "",
            ]
        )
        if result.get("choices"):
            lines.extend(
                [
                    "Повтор записи пилота. Показан расход исходного запуска."
                    if options["engine"] == "replay"
                    else "Локальный запуск модели.",
                    f"Модель {result['choices'][0]['model']}. Токены {sum(x['total_tokens'] for x in result['choices'])}.",
                    "",
                ]
            )
    if item["kind"] == "series":
        lines.extend(
            [
                f"Эпизодов {r['rows']}, семейств {len(r['families'])}.",
                "",
                "| Режим | Попадания | Ложные на контроле | Затраты | Повторы |",
                "|---|---:|---:|---:|---:|",
            ]
        )
        for m, v in r["modes"].items():
            lines.append(
                f"| {MODES[m]} | {v['hits']}/{v['positives']} | {v['controls']}/{v['negatives']} | {v['used']:.2f} | {v['repeats']:.2f} |"
            )
        lines.extend(["", "Контрольная сумма строк " + r["hash"]])
    else:
        lines.extend(["| Карточка | Статус | Уведомления |", "|---|---|---|"])
        for g in r["groups"]:
            lines.append(f"| {g['key']} | {LABELS[g['status']]} | {', '.join(g['refs'])} |")
    lines.extend(["", "Выводы ограничены переданными наблюдениями и учебной моделью."])
    return "\n".join(lines) + "\n"
