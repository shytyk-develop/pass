import json

import httpx
import pytest

from app import stacks
from app.stacks import _recognize
from tests.conftest import git_sha, log_in, repo

pytestmark = pytest.mark.anyio

SVG = '<svg xmlns="http://www.w3.org/2000/svg"/>'


@pytest.fixture(autouse=True)
def nothing_kept():
    stacks._kept.clear()


def package(*names: str) -> str:
    return json.dumps({"dependencies": dict.fromkeys(names, "1")})


async def listed(client, stacks: bool = True) -> dict[str, dict]:
    response = await client.get("/github/repos", params={"stacks": stacks})
    assert response.status_code == 200
    return {r["full_name"].split("/")[1]: r for r in response.json()["repos"]}


def recognize(*files: str, **texts: str):
    known = {"package.json": texts.get("package", ""), "pyproject.toml": texts.get("project", "")}
    return _recognize(set(files), known | {"requirements.txt": texts.get("requirements", "")})


async def test_a_repository_is_recognized_by_its_files():
    for expected, found in {
        ("nextjs", True): recognize("package.json", package=package("react-dom", "next")),
        ("expo", False): recognize("package.json", package=package("react-dom", "expo")),
        ("telegram", False): recognize(requirements="# Django bot\naiogram==3.1\nfastapi\n"),
        ("fastapi", False): recognize(project='description = "x"\ndependencies = ["fastapi>=0.1"]'),
        ("django", True): recognize(project="[tool.poetry.dependencies]\nDjango = '^5'"),
        ("wordpress", True): recognize("style.css", "functions.php"),
        ("shopify", True): recognize("sections", "templates", "layout", "config"),
        ("html", True): recognize("index.html"),
        ("node", False): recognize("package.json", package="not json"),
    }.items():
        assert found == expected
    assert recognize("readme.md", requirements="flask-cors\n# flask\nnumpy") is None
    assert recognize("package.json", package='["next"]') == ("node", False)


async def test_the_list_says_what_each_repository_is(client, github, monkeypatch):
    monkeypatch.setattr(stacks, "BATCH", 6)
    names = ["shop", "bot", "mono", "closed", "stock", "empty"]
    github.installations["octocat"] = {1: [repo(i, f"octocat/{n}") for i, n in enumerate(names, 1)]}
    github.files = {
        "octocat/shop": {"package.json": package("next"), "src/app/icon.svg": SVG, "README.md": ""},
        "octocat/bot": {"requirements.txt": "aiogram", "main.py": "pass"},
        # The site is in a folder, next to a server and to things that do not count.
        "octocat/mono": {
            "docs/package.json": package("gatsby"),
            "api/requirements.txt": "fastapi",
            "web/package.json": package("vite", "vue"),
            "web/public/favicon.svg": SVG + " ",
        },
        "octocat/stock": {"public/index.html": "<p>", "favicon.ico": "from a template"},
    }
    monkeypatch.setattr(stacks, "STOCK_ICONS", {git_sha("from a template")})
    await log_in(client, github)
    assert {r["is_site"] for r in (await listed(client, stacks=False)).values()} == {None}
    found = await listed(client)
    assert {n: (r["stack"], r["is_site"], r["icon"]) for n, r in found.items()} == {
        "shop": ("nextjs", True, git_sha(SVG)),
        "bot": ("telegram", False, None),
        "mono": ("vue", True, git_sha(SVG + " ")),
        "stock": ("html", True, None),
        "closed": (None, False, None),
        "empty": (None, False, None),
    }
    assert github.queries == [6, 1]
    assert await listed(client, stacks=False) == found  # known by now, and at once
    # Only the one with a new push is read again.
    github.installations["octocat"][1][1]["pushed_at"] = "2026-02-01T10:00:00Z"
    github.files["octocat/bot"] = {"index.html": ""}
    assert (await listed(client))["bot"]["stack"] == "html"
    assert github.queries == [6, 1, 1]


@pytest.mark.parametrize(
    "answer",
    [
        httpx.ConnectError("gone"),
        httpx.Response(502, text="<html>"),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"errors": [{"message": "Something went wrong"}]}),
    ],
)
async def test_the_list_comes_without_stacks_too(client, github, answer):
    github.installations["octocat"] = {1: [repo(1, "octocat/shop", language="CSS")]}
    github.graphql_answer = answer
    await log_in(client, github)
    shop = (await listed(client))["shop"]
    assert (shop["language"], shop["stack"], shop["is_site"]) == ("CSS", None, None)
    # Not remembered as unknown: the next time it is read again.
    github.graphql_answer, github.files = None, {"octocat/shop": {"index.html": ""}}
    assert (await listed(client))["shop"]["stack"] == "html"


async def test_many_repositories_are_read_in_parts(client, github, monkeypatch):
    monkeypatch.setattr(stacks, "MAX_READ", 12)
    github.installations["octocat"] = {1: [repo(i, f"octocat/r{i}") for i in range(1, 21)]}
    github.files = {f"octocat/r{i}": {"index.html": ""} for i in range(1, 21)}
    await log_in(client, github)
    found = await listed(client)
    assert sorted(github.queries) == [2, 5, 5]
    assert [r["is_site"] for r in found.values()].count(True) == 12


async def test_icon_of_a_repository(client, github):
    github.installations["octocat"] = {1: [repo(1, "octocat/shop")]}
    github.files = {"octocat/shop": {"icon.svg": SVG, "index.html": "<!doctype html><script>"}}
    await log_in(client, github)
    icon = await client.get(f"/github/repos/octocat/shop/icon/{git_sha(SVG)}")
    assert (icon.status_code, icon.text) == (200, SVG)
    assert icon.headers["content-type"].startswith("image/svg+xml")
    assert "sandbox" in icon.headers["content-security-policy"]
    assert icon.headers["x-content-type-options"] == "nosniff"
    page = git_sha(github.files["octocat/shop"]["index.html"])
    for path in (f"octocat/shop/icon/{page}", f"anna/secret/icon/{git_sha(SVG)}"):
        assert (await client.get(f"/github/repos/{path}")).status_code == 204
    for path in ("shop/icon/main", f"%2e%2e/icon/{page}", f"a%23b/icon/{page}"):
        assert (await client.get(f"/github/repos/octocat/{path}")).status_code in (404, 422)
