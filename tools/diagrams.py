"""Render local PlantUML sources for the documentation (no rendering service)."""

import argparse
import re
import subprocess
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def render(jar):
    for diagram in sorted(DOCS.glob("*.puml")):
        cli = [
            "java",
            "-Djava.awt.headless=true",
            "-jar",
            str(jar),
            "-charset",
            "UTF-8",
            "-nometadata",
            "-tsvg",
            "-failfast2",
            "-pipe",
        ]
        content = subprocess.run(
            cli, input=diagram.read_bytes(), stdout=subprocess.PIPE, check=True
        ).stdout.decode("utf-8")
        if not content.startswith("<svg "):
            raise ValueError(diagram.name)
        # Some SVG viewers ignore the root CSS background and inherit a dark page.
        content = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL)
        content = content.replace('preserveAspectRatio="none"', 'preserveAspectRatio="xMidYMid meet"')
        content = content.replace("<g>", '<rect width="100%" height="100%" fill="#fff"/><g>', 1)
        diagram.with_suffix(".svg").write_text(content.rstrip() + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("jar", type=Path, help="plantuml-1.2025.10.jar")
    render(parser.parse_args().jar)
