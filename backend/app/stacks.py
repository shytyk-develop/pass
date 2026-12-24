"""What a repository is: what it is built with, whether that is a website, and its own icon.

People choose a repository by looking for their site among everything else they have. GitHub's list
knows only a language, so this reads a few file names and manifests of all repositories together.
"""
import asyncio
import json
import logging
import re
from typing import Any, NamedTuple

import httpx

from app.github import GitHubError, read_objects
from app.icons import ICON_LIMIT

logger = logging.getLogger("pass.stacks")

TIME_LIMIT = 12.0  # for all of them; what is known by then is kept
# GitHub gives up on a query after 10 seconds, and answers small ones side by side much sooner.
BATCH = 5  # repositories in one query
AT_ONCE = 6  # queries at the same time
MAX_READ = 300  # the latest repositories; the others keep their language only
MAX_KEPT = 3000
MAX_FOLDERS = 5  # of one repository, to look for the site in when it is not at the top


class Stack(NamedTuple):
    name: str | None = None  # see STACKS in the web app's src/lib/stacks.ts
    is_site: bool = False
    icon: str | None = None  # the picture's sha


# In memory only: (repository, its last push, branch) → what it is. A push makes a new entry.
_kept: dict[tuple, Stack] = {}

# The first match wins: Next.js also has React, and Expo has it without being a website.
PACKAGES = (
    ("next", "nextjs", True),
    ("nuxt", "nuxt", True),
    ("@sveltejs/kit", "svelte", True),
    ("astro", "astro", True),
    ("gatsby", "gatsby", True),
    ("@remix-run/react", "remix", True),
    ("@react-router/dev", "reactrouter", True),
    ("@11ty/eleventy", "eleventy", True),
    ("@angular/core", "angular", True),
    ("expo", "expo", False),
    ("react-native", "react", False),
    ("electron", "electron", False),
    ("vue", "vue", True),
    ("svelte", "svelte", True),
    ("solid-js", "solid", True),
    ("react-dom", "react", True),
    ("vite", "vite", True),
    ("telegraf", "telegram", False),
    ("grammy", "telegram", False),
    ("node-telegram-bot-api", "telegram", False),
    ("discord.js", "discord", False),
    ("@nestjs/core", "nestjs", False),
    ("express", "express", False),
    ("fastify", "fastify", False),
)
PYTHON = (
    (r"aiogram|python-telegram-bot|pytelegrambotapi|telethon|pyrogram", "telegram", False),
    (r"discord\.py|py-cord", "discord", False),
    (r"django", "django", True),
    (r"fastapi", "fastapi", False),
    (r"flask", "flask", False),
)
MANIFESTS = ("package.json", "requirements.txt", "pyproject.toml")
# Where a site usually is when it shares its repository, and folders that never are the project.
LIKELY = ("web", "website", "site", "frontend", "client", "www", "app", "apps", "landing")
ASIDE = {
    *("node_modules", "vendor", "dist", "build", "docs", "examples", "example", "test", "tests"),
    *("e2e", "scripts", "public", "static", "assets", "src", "lib", "components", "migrations"),
}

ICON_FOLDERS = ("app", "src/app", "public", "static", "assets", "src/assets", "")
ICON_NAMES = [
    f"{name}.{kind}"
    for name in ("icon", "favicon", "apple-icon", "apple-touch-icon", "logo")
    for kind in ("svg", "png", "webp", "ico")
]
# The icons that templates come with. They say what a project was started from, not whose it is.
STOCK_ICONS = {
    "718d6fea4835ec2d246af9800eddb7ffb276240c",  # Next.js
    "af98450595e8b8efd9e505cddc5ed705b665a4d8",
    "6893eb13237060adc0c968a690149a49faa2d7d3",  # Vite
    "0906f9ca5ea46fa7481d645fa1fd380cba0428ad",
    "a11777cc471a4344702741ab1c8a588998b1311a",  # Create React App
    "9dfc1c058cebbef8b891c5062be6f31033d7d186",
    "df36fcfb72584e00488330b560ebcf34a41c64c2",  # Vue
    "7565660356e5b3723c9c33d508b830c9cfbea29f",
    "57614f9c967596fad0a3989bec2b1deff33034f6",  # Angular
    "7f48a94d16071d6c8d06478c7458ab12e675019c",  # Astro
    "f157bd1c5e287c70a508a98a13f538491aa4dafc",
    "18993ad91cfd43e03b074dd0b5cc3f37ab38e49c",  # Nuxt
    "cc5dc66a3a524f4167cc097452cbe3c3883a684c",  # SvelteKit
    "825b9e65af7c104cfb07089bb28659393b4f2097",
}


async def add_stacks(token: str, repos: list[dict[str, Any]], read: bool) -> None:
    """Give every repository `stack`, `is_site` and `icon`. `is_site` stays None when it is unknown.

    Without `read` only what is known already, which takes no time. With it this may take seconds.
    Never raises because of GitHub: the list is of use without this too.
    """
    for repo in repos:
        repo |= {"stack": None, "is_site": None, "icon": None}
    latest = sorted(repos, key=lambda repo: repo["pushed_at"] or "", reverse=True)[:MAX_READ]
    unknown = [repo for repo in latest if _key(repo) not in _kept] if read else []
    turns = asyncio.Semaphore(AT_ONCE)

    async def read_batch(batch: list[dict[str, Any]]) -> None:
        async with turns:
            try:
                await _read(token, batch)
            except (GitHubError, httpx.HTTPError, ValueError) as exc:
                logger.warning("Stacks not read: %r", exc)

    batches = [unknown[i : i + BATCH] for i in range(0, len(unknown), BATCH)]
    try:
        async with asyncio.timeout(TIME_LIMIT):
            await asyncio.gather(*map(read_batch, batches))
    except TimeoutError:
        logger.warning("Stacks not read in time")
    for repo in latest:
        if found := _kept.get(_key(repo)):
            repo |= {"stack": found.name, "is_site": found.is_site, "icon": found.icon}


def _key(repo: dict[str, Any]) -> tuple:
    return repo["id"], repo["pushed_at"], repo["default_branch"]


async def _read(token: str, repos: list[dict[str, Any]]) -> None:
    """Look at the top of each repository, and into its folders where that did not show a site."""
    tops = await read_objects(token, {repo["node_id"]: _paths("") for repo in repos})
    folders = {
        node_id: found
        for node_id, objects in tops.items()
        if not _judge("", objects).is_site and (found := _folders(objects[""]))
    }
    wanted = {node_id: [p for f in found for p in _paths(f)] for node_id, found in folders.items()}
    inside = await read_objects(token, wanted) if wanted else {}
    while len(_kept) + len(repos) > MAX_KEPT:
        del _kept[next(iter(_kept))]
    for repo in repos:
        node_id = repo["node_id"]
        stacks = [
            _judge("", tops[node_id]),
            *(_judge(folder, inside[node_id]) for folder in folders.get(node_id, ())),
        ]
        # The website, when there is one. Otherwise the first thing that was recognized.
        named = [stack for stack in stacks if stack.name]
        best = next((stack for stack in named if stack.is_site), named[0] if named else Stack())
        _kept[_key(repo)] = best._replace(icon=best.icon or stacks[0].icon)


def _paths(place: str) -> list[str]:
    """What to read in a place: "" is the top, "web/" is a folder."""
    return [*(place + file for file in MANIFESTS), *(place + f for f in ICON_FOLDERS if f), place]


def _names(tree: dict | None) -> dict[str, dict]:
    return {entry["name"].lower(): entry for entry in (tree or {}).get("entries") or []}


def _folders(top: dict | None) -> list[str]:
    folders = [
        entry["name"] + "/"
        for name, entry in _names(top).items()
        if entry["type"] == "tree" and name not in ASIDE and not name.startswith(".")
    ]
    return sorted(folders, key=lambda f: f[:-1].lower() not in LIKELY)[:MAX_FOLDERS]


def _judge(place: str, objects: dict[str, dict | None]) -> Stack:
    texts = {file: (objects.get(place + file) or {}).get("text") or "" for file in MANIFESTS}
    # A page on its own is often kept in public/.
    page = {"index.html"} & set(_names(objects.get(place + "public")))
    name, is_site = _recognize(set(_names(objects.get(place))) | page, texts) or (None, False)
    return Stack(name, is_site, _icon(place, objects))


def _recognize(files: set[str], texts: dict[str, str]) -> tuple[str, bool] | None:
    packages = _packages(texts["package.json"])
    for package, name, is_site in PACKAGES:
        if package in packages:
            return name, is_site
    if {"sections", "templates", "layout"} <= files:
        return "shopify", True
    if files & {"wp-content", "wp-config.php"} or {"style.css", "functions.php"} <= files:
        return "wordpress", True
    if "artisan" in files:
        return "laravel", True
    if {"config.ru", "gemfile"} <= files:
        return "rails", True
    if "_config.yml" in files:
        return "jekyll", True
    if files & {"hugo.toml", "hugo.yaml"} or {"config.toml", "archetypes"} <= files:
        return "hugo", True
    python = texts["requirements.txt"] + "\n" + texts["pyproject.toml"]
    for pattern, name, is_site in PYTHON:
        # A dependency starts its line, or a quoted string in pyproject.toml.
        if re.search(rf"""(?im)(?:^[ \t]*["']?|["'])(?:{pattern})(?![\w.-])""", python):
            return name, is_site
    if "pubspec.yaml" in files:
        return "flutter", False
    if "index.html" in files:
        return "html", True
    return ("node", False) if "package.json" in files else None


def _packages(text: str) -> set[str]:
    try:
        package = json.loads(text)
    except ValueError:
        return set()
    if not isinstance(package, dict):
        return set()
    groups = (package.get("dependencies"), package.get("devDependencies"))
    return {name for group in groups if isinstance(group, dict) for name in group}


def _icon(place: str, objects: dict[str, dict | None]) -> str | None:
    for folder in ICON_FOLDERS:
        files = _names(objects.get(place + folder))
        for name in ICON_NAMES:
            file = files.get(name)
            if (
                file
                and file["type"] == "blob"
                and 0 < file["size"] <= ICON_LIMIT
                and file["oid"] not in STOCK_ICONS
            ):
                return file["oid"]
    return None
