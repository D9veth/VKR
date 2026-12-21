"""Regenerate the two publication figures directly from benchmark CSV files."""

from __future__ import annotations

import csv
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INK = "#172535"
BLUE = "#1E4E79"
GRAY = "#485566"
GRID = "#CBD1D8"


def read(name):
    with (ROOT / "benchmark" / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def percent(value):
    return f"{100 * value:.1f}".replace(".", ",")


class Figure:
    def __init__(self, height, title, description):
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {height}" width="960" height="{height}"'
            ' role="img" aria-labelledby="title desc">',
            f'<title id="title">{escape(title)}</title>',
            f'<desc id="desc">{escape(description)}</desc>',
            '<rect width="100%" height="100%" fill="#fff"/>',
            f'<g font-family="Arial, Liberation Sans, sans-serif" fill="{INK}">',
        ]

    def text(self, x, y, value, anchor="middle", size=21):
        self.parts.append(
            f'<text x="{x:g}" y="{y:g}" font-size="{size}" text-anchor="{anchor}">{escape(str(value))}</text>'
        )

    def line(self, x1, y1, x2, y2, color=GRID, width=1, dashed=False):
        dash = ' stroke-dasharray="9 6"' if dashed else ""
        self.parts.append(
            f'<path d="M{x1:g} {y1:g} L{x2:g} {y2:g}" stroke="{color}" stroke-width="{width}"{dash}/>'
        )

    def point(self, x, y, square=False):
        if square:
            self.parts.append(
                f'<rect x="{x - 9:g}" y="{y - 9:g}" width="18" height="18" fill="white" '
                f'stroke="{GRAY}" stroke-width="2.5"/>'
            )
        else:
            self.parts.append(f'<circle cx="{x:g}" cy="{y:g}" r="6.5" fill="{BLUE}"/>')

    def svg(self):
        return "\n".join([*self.parts, "</g>", "</svg>", ""])


def labels():
    arms = (
        ("queue", "Порядок поступления"),
        ("history", "Только история"),
        ("cue", "Только метка"),
        ("both", "Метка и история"),
    )
    data = {(r["arm"], r["setting"]): float(r["hit"]) for r in read("ablation/summary.csv")}
    fig = Figure(
        314,
        "Влияние меток на выбор сообщения",
        "Доля попаданий при исходных метках и в среднем по всем циклическим сдвигам. "
        "Совпадающие точки обозначены кругом внутри квадрата.",
    )
    fig.text(10, 30, "Порядок выбора", "start")
    fig.text(465, 30, "Доля попаданий, %")
    for x, name, square in [(695, "Исходно", False), (814, "По сдвигам", True)]:
        fig.point(x, 23, square)
        fig.text(x + 16, 30, name, "start", 20)
    fig.line(8, 46, 949, 46, INK, 1.6)
    for tick in range(40, 81, 10):
        x = 275 + (tick - 40) * 9.5
        fig.line(x, 58, x, 266)
        fig.text(x, 299, tick, size=20)
    fig.line(275, 266, 655, 266, GRAY, 1.5)
    for i, (key, name) in enumerate(arms):
        a, b = (data[key, setting] for setting in ("original", "rotated"))
        if not (0.4 <= min(a, b) <= max(a, b) <= 0.8):
            raise ValueError("Нужна другая шкала для доли попаданий")
        x, xx = [275 + (value * 100 - 40) * 9.5 for value in (a, b)]
        y = 83 + i * 52
        fig.text(10, y + 7, name, "start")
        fig.line(x, y, xx, y, GRAY, 2.2)
        fig.point(xx, y, True)
        fig.point(x, y)
        fig.text(753, y + 7, percent(a))
        fig.text(880, y + 7, percent(b))
    return fig.svg()


def budget():
    rows = read("results/sensitivity.csv")
    hits = {
        (row["mode"], int(row["cap"])): float(row["hit"])
        for row in rows
        if row["split"] == "all" and row["cue"] == "normal"
    }
    fig = Figure(
        460,
        "Доля попаданий при трёх значениях бюджета",
        "Фиксированный и адаптивный порядок при общем контексте. "
        "Измерения при бюджете 36, 60 и 96 условных единиц на эпизод.",
    )
    fig.text(16, 30, "Доля попаданий, %", "start")
    for tick in range(0, 101, 20):
        y = 374 - tick * 3
        fig.line(76, y, 928, y, GRID if tick else GRAY, 1.5)
        fig.text(60, y + 7, tick, "end", 20)
    fig.line(76, 74, 76, 374, GRAY, 1.5)

    def bar(x, y, w, h, fill):
        fig.parts.append(
            f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" stroke="{INK}" stroke-width="1.2"/>'
        )

    for i, (mode, label, shade) in enumerate(
        (("shared", "Фиксированный порядок", "#E1E6EB"), ("adaptive", "Адаптивный порядок", BLUE))
    ):
        key = (319, 652)[i]
        bar(key, 13, 25, 17, shade)
        fig.text(key + 36, 30, label, "start")
        for group, cap in enumerate((36, 60, 96)):
            center = 220 + group * 282
            x = center + (2 * i - 1) * 44
            value = hits[mode, cap]
            y = 374 - value * 300
            bar(x - 39, y, 78, 300 * value, shade)
            fig.parts.append(f'<rect x="{x - 28:g}" y="{y - 31:g}" width="56" height="24" fill="white"/>')
            fig.text(x, y - 12, percent(value))
            if not i:
                fig.text(center, 405, cap)
    fig.text(501, 444, "Бюджет на эпизод, усл. ед.")
    return fig.svg()


if __name__ == "__main__":
    for stem, generate in (("label-control", labels), ("budget", budget)):
        (ROOT / "docs" / f"{stem}.svg").write_text(generate(), encoding="utf-8")
