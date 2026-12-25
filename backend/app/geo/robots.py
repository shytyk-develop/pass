"""robots.txt, read the way search crawlers read it: RFC 9309.

Not urllib.robotparser: that one takes the first rule that fits instead of the longest, and knows no
wildcards, so it would call pages open that are closed, and the other way round.
"""
from __future__ import annotations

import re
from typing import NamedTuple
from urllib.parse import quote

LIMIT = 512 * 1024  # crawlers have to read 500 KiB, and most stop there
MAX_RULES = 10_000  # each is compared with every page and crawler

# They read pages to answer questions with them. Those that collect text for training are in checks.py.
SEARCH_BOTS = ("OAI-SearchBot", "Claude-SearchBot", "PerplexityBot", "Googlebot", "Bingbot")

TOKEN = re.compile(r"[A-Za-z_-]+")
ESCAPED = re.compile(r"%([0-9A-Fa-f]{2})")
UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


class Rule(NamedTuple):
    allow: bool
    pattern: str  # ready to be compared
    text: str  # the line as it is in the file


class Group(NamedTuple):
    agents: set[str]  # in lower case; “*” is everyone who has no group of their own
    rules: list[Rule]


def comparable(path: str) -> str:
    """The same address written in different ways becomes the same text."""

    def one(match: re.Match[str]) -> str:
        char = chr(int(match[1], 16))
        return char if char in UNRESERVED else match[0].upper()

    return ESCAPED.sub(one, quote(path, safe="%/?#[]@!$&'()*+,;=:~", errors="replace"))


def _fits(pattern: str, path: str) -> bool:
    """`*` stands for any characters, and `$` at the end for the end. The rest is a beginning.

    Without a regular expression: a file with many stars in one line would make it run forever.
    """
    ends = pattern.endswith("$")
    first, *rest = (pattern[:-1] if ends else pattern).split("*")
    if not path.startswith(first):
        return False
    if not rest:
        return not ends or path == first
    at = len(first)
    *middle, last = rest
    for part in middle:
        found = path.find(part, at)
        if found < 0:
            return False
        at = found + len(part)
    if ends:
        return len(path) - len(last) >= at and path.endswith(last)
    return path.find(last, at) >= 0


class Robots:
    def __init__(self, text: str = "") -> None:
        """An empty text, as for a site without the file, lets everybody in."""
        self.groups: list[Group] = []
        self.sitemaps: list[str] = []
        rules = 0
        naming = False  # the lines before this one name the crawlers of a group
        for raw in re.split(r"\r\n|\r|\n", text.removeprefix("\ufeff")):
            line = raw.split("#", 1)[0].strip()
            key, colon, value = line.partition(":")
            key, value = key.strip().lower(), value.strip()
            if not colon:
                continue
            if key == "user-agent":
                if not naming:
                    self.groups.append(Group(set(), []))
                naming = True
                token = "*" if value.split()[:1] == ["*"] else TOKEN.match(value)
                if token:
                    self.groups[-1].agents.add(token if token == "*" else token[0].lower())
            elif key in ("allow", "disallow"):
                naming = False
                if value and self.groups and rules < MAX_RULES:  # before the first crawler they are nobody's
                    rules += 1
                    self.groups[-1].rules.append(Rule(key == "allow", comparable(value), line))
            elif key == "sitemap" and value:
                self.sitemaps.append(value)  # belongs to no group, and does not end one

    def rules_for(self, bot: str) -> list[Rule]:
        """Of all groups with its name; only without any, those for everyone."""
        for name in (bot.lower(), "*"):
            groups = [group for group in self.groups if name in group.agents]
            if groups:
                return [rule for group in groups for rule in group.rules]
        return []

    def rule(self, bot: str, path: str) -> Rule | None:
        """The one that decides: the longest that fits, and of two equal ones the one that allows."""
        path = comparable(path or "/")
        fitting = [rule for rule in self.rules_for(bot) if _fits(rule.pattern, path)]
        return max(fitting, key=lambda rule: (len(rule.pattern), rule.allow), default=None)

    def allows(self, bot: str, path: str) -> bool:
        rule = self.rule(bot, path)
        return rule is None or rule.allow
