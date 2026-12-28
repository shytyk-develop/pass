"""Puts app/templates/olostep.py into the workflow file, where it runs: `python -m app.geo.olostep_copy`.

A site's repository gets one file from Pass and no more, so the script has to be inside of it.
"""
from __future__ import annotations

import re
import textwrap
from pathlib import Path

TEMPLATES = Path(__file__).parent.parent / "templates"
PLACE = re.compile(r"(?<=\n          OLOSTEP: &olostep \|\n).*?(?=\n        run: \|\n)", re.S)


def with_script(workflow: str, script: str) -> str:
    text = textwrap.indent(script.rstrip("\n"), " " * 12)
    done, count = PLACE.subn(lambda _: text, workflow)
    if count != 1:
        raise ValueError("The workflow has no place for the script")
    return done


if __name__ == "__main__":
    file = TEMPLATES / "pass-agent.yml"
    file.write_text(with_script(file.read_text(), (TEMPLATES / "olostep.py").read_text()))
