"""An original, closed-world web fixture and a separately generated answer key.

The coordinator sees only Board.tickets and four typed read methods. No URLs,
credentials, request bodies or arbitrary Python can enter the test interface.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from html.parser import HTMLParser
from random import Random

from .rules import RULES, Card, catalog

SEED = 25126
PAIRS = 5
PROTOCOL = "sverka-1"
CUES = ("запись", "обновление", "расхождение")
ORIGINS = ("каталог", "лента", "архив")


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value) -> str:
    return sha256(dump(value).encode()).hexdigest()


def rng(*parts) -> Random:
    return Random(int(digest(parts)[:16], 16))


@dataclass(frozen=True)
class Case:
    family: int
    pair: int
    changed: bool
    seed: int = SEED

    def __post_init__(self):
        if not (
            type(self.family) is int
            and 1 <= self.family <= len(RULES)
            and type(self.pair) is int
            and 1 <= self.pair <= 100
            and type(self.changed) is bool
            and type(self.seed) is int
            and 0 <= self.seed < 2**31
        ):
            raise ValueError("Недопустимые параметры конфигурации")

    @property
    def uid(self):
        return digest([PROTOCOL, *asdict(self).values()])[:12]

    @property
    def family_id(self):
        return f"F{self.family:02}"

    @property
    def split(self):
        return catalog()[self.family - 1]["split"]


def cases(seed=SEED, pairs=PAIRS, split="all"):
    if not (type(pairs) is int and 1 <= pairs <= 100 and split in ("dev", "holdout", "all")):
        raise ValueError("Проверьте число пар и выборку")
    for f in catalog():
        if split != "all" and split != f["split"]:
            continue
        for p in range(1, pairs + 1):
            for changed in (True, False):
                yield Case(int(f["id"][1:]), p, changed, seed)


@dataclass(frozen=True)
class Ticket:
    ref: str
    cue: str
    origin: str
    bundle: str


@dataclass(frozen=True)
class Answer:
    # Only an external judge receives this object.
    faults: tuple[str, ...]
    keys: tuple[str, ...]
    signals: int


@dataclass(frozen=True)
class Entry:
    key: str
    card: Card
    display: bool
    transient: bool
    stale: bool


class Marker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []

    def handle_starttag(self, tag, attrs):
        if tag == "output" and dict(attrs).get("data-state") in ("0", "1"):
            self.values.append(dict(attrs)["data-state"] == "1")


def parse_page(page):
    parser = Marker()
    parser.feed(page)
    parser.close()
    if len(parser.values) != 1:
        raise ValueError("Ожидался один признак на странице")
    return parser.values[0]


class Board:
    """A read-only projection of an issue desk. No key or labels in the inbox."""

    def __init__(self, symbol, tickets, rows):
        self.symbol = symbol
        self.tickets = tuple(tickets)
        self._rows = rows
        self._rule = next(f for f in RULES if f.__name__ == symbol)

    def context(self, ref):
        v = self._rows[ref]
        return {"key": v.key, "revision": v.card.revision, "kind": v.card.kind}

    def expected(self, ref):
        return self._rule(self._rows[ref].card)

    def page(self, ref):
        # The signal is the state actually rendered by the local web component.
        v = self._rows[ref]
        state = v.display ^ v.transient ^ v.stale
        title = "Видно" if state else "Скрыто"
        return (
            '<!doctype html><html lang="ru"><meta charset="utf-8">'
            "<title>Картотека</title><article><h1>Картотека</h1>"
            f"<p>{v.key} · редакция {v.card.revision}</p>"
            f'<output data-state="{int(state)}">{title}</output></article></html>'
        )

    def confirm(self, ref):
        # A repeat removes a transient read, but not a shared stale projection.
        v = self._rows[ref]
        return v.display ^ v.stale

    def export(self):
        return dict(
            symbol=self.symbol,
            tickets=[asdict(x) for x in self.tickets],
            rows={k: asdict(v) for k, v in self._rows.items()},
        )

    @classmethod
    def restore(cls, payload):
        return cls(
            payload["symbol"],
            [Ticket(**x) for x in payload["tickets"]],
            {k: Entry(**{**v, "card": Card(**v["card"])}) for k, v in payload["rows"].items()},
        )


def build(case: Case, repeat=0):
    """The pair shares every feature except a single change of displayed state.

    None of the parameters used for the mutation are given to the agents.
    Repeats only vary arrival order. Both sides of a pair use identical ordering.
    """
    if type(repeat) is not int or not 0 <= repeat < 1000:
        raise ValueError("Некорректный номер повтора")
    common = [PROTOCOL, case.seed, case.family, case.pair]
    r = rng(*common, "catalog")
    size = 7 + (case.pair - 1) % 5
    fn = RULES[case.family - 1]
    pool = []
    for i in range(size):
        rev = r.randint(2, 8)
        card = Card(
            *(bool(r.getrandbits(1)) for _ in range(6)),
            day=r.randint(0, 7),
            expires=r.randint(2, 7),
            copies=r.randint(0, 4),
            revision=rev,
            seen=rev - r.randrange(3),
            kind=r.choice(("обложка", "выпуск", "текст")),
            marked=bool(r.getrandbits(1)),
            consent=bool(r.getrandbits(1)),
        )
        pool.append((digest([*common, i, "revision"])[:7].upper(), card))
    # A mix of noisy hints and neutral notifications. Hint channels are
    # identical for both members of a pair. This bias is explicitly measured.
    cues = [i % 3 for i in range(size)]
    r.shuffle(cues)
    focus = r.choices(range(size), weights=[(1, 2, 4)[x] for x in cues], k=1)[0]
    others = [i for i in range(size) if i != focus]
    r.shuffle(others)
    transient = set(others[: 1 + case.pair % 2])
    # Some negative controls have a correlated two-read instrumentation error.
    stale = others[-1] if r.random() < 0.19 else -1
    items, rows = [], {}
    for i, (key, card) in enumerate(pool):
        changed = case.changed and i == focus
        row = Entry(key, card, bool(fn(card)) ^ changed, i in transient, i == stale)
        bundle = f"П{1 + i // 2}"
        for j in range(1 + r.choices((0, 1, 2), (5, 4, 1))[0]):
            ref = digest([*common, i, j])[:8]
            items.append(Ticket(ref, CUES[cues[i]], ORIGINS[j], bundle))
            rows[ref] = row
    if len(rows) != len(items) or len({p[0] for p in pool}) != size:
        raise RuntimeError("Конфликт идентификаторов. Выберите другое начальное значение")
    rng(*common, repeat, "arrival").shuffle(items)
    label = Answer((pool[focus][0],) if case.changed else (), tuple(x[0] for x in pool), len(items))
    return Board(fn.__name__, items, rows), label
