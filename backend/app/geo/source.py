"""Whether a repository is the source of the live site: findings about the code of another site help nobody.

Whole sentences of the site are looked for in the files. Two of them are enough, so for the right repository a few
files are read. That they are not there is said only after all files that could have them were read, and not when the
texts seem to come from somewhere else: then a repository can be the right one without a word of them.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
from collections.abc import Sequence
from urllib.parse import quote, urlsplit

import httpx

from app.auth import AuthError
from app.github import GitHubClient, GitHubError

logger = logging.getLogger("pass.audit")

FOREIGN = "This repository doesn’t look like the source of this site"

ENOUGH = 2
FEW = 5  # with fewer sentences than this nothing can be said
MAX_SENTENCES, MAX_FILES, MAX_BYTES = 300, 400, 400_000
AT_ONCE = 8

KINDS = (
    "html htm mdx md njk liquid hbs ejs pug astro vue svelte tsx jsx ts js mjs json yml yaml toml "
    "php twig erb haml rb py go cs cshtml razor txt po xml"
).split()
ELSEWHERE = re.compile(r"(?:^|/)(?:node_modules|vendor|\.git|\.github|\.next|coverage|__tests__|tests?|fixtures)/", re.I)
# They tell about a project, also about somebody else's.
NO_SOURCE = re.compile(r"(?:^|/)(?:readme|changelog|license|agents|claude|package-lock|composer\.lock|pnpm-lock)[^/]*$", re.I)
# The texts are kept in a service or a database.
TEXTS_ELSEWHERE = re.compile(
    r"contentful|@sanity/|\bsanity\.io|prismicio|storyblok|datocms|strapi|hygraph|payloadcms|@notionhq|tina(?:cms)?/|ghost/content-api"
    r"|wp-content|wp_head\(|wp-json|shopify|webflow|directus|butter-?cms|keystatic|django\.db|activerecord|@prisma/client",
    re.I,
)
TAGS = re.compile(r"<[^<>]{0,300}>")
CODED = re.compile(r"\\u([0-9a-fA-F]{4})")


def _letters(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())


def sentences(texts: Sequence[dict[str, str]]) -> list[str]:
    """Lines that are long enough to stand nowhere else."""
    lines = (_letters(line) for page in texts for line in page["text"].split("\n"))
    return list(dict.fromkeys(line[:200] for line in lines if len(line) >= 20))[:MAX_SENTENCES]


def _found(text: str, wanted: set[str]) -> set[str]:
    text = html.unescape(CODED.sub(lambda m: chr(int(m[1], 16)), text))
    both = _letters(text), _letters(TAGS.sub("", text))
    return {one for one in wanted if any(one in own for own in both)}


async def _look(gh: GitHubClient, branch: str, wanted: set[str], host: str) -> bool | None:
    commit = await gh.get_ref_sha(branch)
    tree = await gh.get_tree(commit, recursive=True)
    names = [
        entry["path"]
        for entry in tree["tree"]
        if entry["type"] == "blob" and entry["path"].rpartition(".")[2].lower() in KINDS and entry.get("size", 0) <= MAX_BYTES
        and not ELSEWHERE.search(entry["path"]) and not NO_SOURCE.search(entry["path"])
    ]  # fmt: skip
    names.sort(key=lambda name: (KINDS.index(name.rpartition(".")[2].lower()), name))
    found: set[str] = set()
    unsure = bool(tree.get("truncated")) or len(names) > MAX_FILES
    for start in range(0, min(len(names), MAX_FILES), AT_ONCE):
        files = await asyncio.gather(*(gh.read_file(quote(name), ref=commit) for name in names[start : start + AT_ONCE]))
        for text, _ in files:
            found |= await asyncio.to_thread(_found, text, wanted)
            unsure = unsure or bool(TEXTS_ELSEWHERE.search(text)) or host in text.lower()
        if len(found) >= ENOUGH:
            return True
    return None if unsure else False


async def is_source(gh: GitHubClient, branch: str, texts: Sequence[dict[str, str]], address: str) -> bool | None:
    """None: it can't be told."""
    wanted = await asyncio.to_thread(sentences, texts)
    if len(wanted) < FEW:
        return None
    host = (urlsplit(address).hostname or "").removeprefix("www.")
    try:
        return await _look(gh, branch, set(wanted), host)
    except (GitHubError, AuthError, httpx.HTTPError) as exc:
        logger.warning("Can't compare the repository with the site: %r", exc)
        return None
