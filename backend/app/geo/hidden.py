"""What the owner has called not relevant.

Such a finding keeps its row, so the owner can have it back, and later checks and audits leave it hidden. But only as long as
nothing in it is new to the owner: the same words at the same places, or fewer of them. Anything else could be another
problem, so it is shown.
"""
from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from app.geo.checks import MAX_PLACES
from app.reference import size

DISMISSED = "dismissed"
SEEN = "seen"  # in the data of a hidden one: what it said when the owner hid it
TOLD = ("title", "why", "places")
TOLD_BYTES = 4_000  # for the agent
TOLD_PLACES = 3


def _words(text: str) -> str:
    return " ".join(text.split())


def _at(place: dict[str, Any]) -> tuple[str, str]:
    return place.get("file") or place.get("url") or "", _words(place["quote"])


def hide(data: dict[str, Any]) -> dict[str, Any]:
    return {**data, SEEN: {key: data[key] for key in TOLD}}


def unhide(data: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in data.items() if key != SEEN}


def is_known(check: str, seen: dict[str, Any], new: dict[str, Any]) -> bool:
    """The owner has seen all of it. `seen` and `new` are of the same `check`."""
    places = new["places"]
    if not {_at(place) for place in places} <= {_at(place) for place in seen["places"]}:
        return False
    if any("file" in place for place in places):
        # Where something is missing there is nothing to quote, and several things can be missing in one file.
        return any(place["quote"] for place in places) or _words(new["title"]).casefold() == _words(seen["title"]).casefold()
    if check == "search_bots":
        return new["why"] == seen["why"]  # one line of robots.txt can keep out one crawler more, and only the text names them
    # Of many pages only the first ones are kept. How many there are is in the title.
    return len(places) < MAX_PLACES or new["title"] == seen["title"]


def for_the_agent(hidden: Iterable[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    """`hidden`: the check and the data of each, the newest first. As many as there is room for."""
    told: list[dict[str, Any]] = []
    for check, data in hidden:
        seen = data[SEEN]
        told.append({
            "check": check, "title": seen["title"],
            "places": [{"file": p["file"], "quote": p["quote"]} for p in seen["places"][:TOLD_PLACES]],
        })  # fmt: skip
        if size(json.dumps(told, ensure_ascii=False)) > TOLD_BYTES:
            told.pop()
            break
    return told
