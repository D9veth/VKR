"""Replay the published decisions. No model, network or grade is used for picking."""

from __future__ import annotations

import json
from pathlib import Path
from string import ascii_uppercase

ROOT = Path(__file__).resolve().parent.parent / "benchmark" / "mistral"


def pilot_choices(case_id: str) -> list:
    """Gateway: return only the chosen identifiers, positions and accounting."""
    with (ROOT / "choices.jsonl").open(encoding="utf-8") as lines:
        for line in lines:
            entry = json.loads(line)
            if entry["gguf"]["case"] == case_id:
                return [
                    dict(choice=choice, ref=ref)
                    for choice, ref in zip(entry["choices"], entry["refs"], strict=True)
                ]
    raise ValueError("Для этого задания нет записи пилота")


class Recorded:
    def __init__(self, trace):
        self.trace = iter(trace)

    def choose(self, inbox, history):
        entry = next(self.trace, None)
        if not entry:
            raise ValueError("Запись пилота закончилась раньше эпизода")
        choice = entry["choice"]
        code = choice["answer"]
        keys = (ascii_uppercase + "0123456789")[: len(inbox)]
        if len(inbox) != choice["size"] or len(code) != 1 or code not in keys:
            raise ValueError("Порядок сообщений не соответствует записи пилота")
        index = keys.index(code)
        if inbox[index].ref != entry["ref"]:
            raise ValueError("Изменился идентификатор выбранного сообщения")
        return index, choice

    def finish(self):
        if next(self.trace, None) is not None:
            raise ValueError("Не все решения пилота удалось повторить")
