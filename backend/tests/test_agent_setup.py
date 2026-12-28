import asyncio
from pathlib import Path

import httpx
import pytest

from app import agent_setup
from app.agent_setup import VERSIONS, WORKFLOW_PATH, fingerprint, identify
from app.config import get_settings
from app.providers import API_KEY, PROVIDERS, SUBSCRIPTION
from tests.conftest import log_in, repo
from tests.test_sites import ORIGIN, connect, switch_user

pytestmark = pytest.mark.anyio

TEMPLATE = (Path(agent_setup.__file__).parent / "templates" / "pass-agent.yml").read_text()
OAUTH_LINE = "claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"
API_KEY_LINE = "anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}"
EDITED = TEMPLATE.replace("--max-turns 30", "--max-turns 300")

# Every version of the template that Pass has ever put into a repository, without the current one.
OLD = [f.read_text() for f in sorted((Path(__file__).parent / "old_workflows").glob("*.yml"), key=lambda f: int(f.stem))]
# The last one that read a single key of Claude's. The later ones are told which of the two to use.
ONE_KEY = next(c for c in reversed(OLD) if OAUTH_LINE in c)


def with_api_key(content: str) -> str:
    return content.replace(OAUTH_LINE, API_KEY_LINE)


@pytest.fixture
async def agent(client, github, pauses) -> str:
    """The address of a connected site's agent."""
    github.installations["octocat"] = {1: [repo(10, "octocat/a", branch="trunk")]}
    await log_in(client, github)
    return f"/sites/{(await connect(client)).json()['id']}/agent"


async def post(client, url: str):
    return await client.post(url, headers=ORIGIN)


async def state(client, url: str) -> str:
    response = await client.get(url)
    assert response.status_code == 200
    return response.json()["state"]


# --- Knowing our own file -----------------------------------------------------------------


@pytest.mark.parametrize(
    "content, kind, auth",
    [
        (TEMPLATE, "current", None),  # it runs every provider, and Claude with either key
        (TEMPLATE.replace("\n", "\r\n"), "current", None),
        (TEMPLATE.replace("\n", " \t\n") + "\n\n", "current", None),
        (TEMPLATE.rstrip("\n"), "current", None),
        (OLD[-1], "old", None),
        (ONE_KEY, "old", SUBSCRIPTION),
        (with_api_key(ONE_KEY), "old", API_KEY),
        (with_api_key(ONE_KEY).replace("\n", "\r\n"), "old", API_KEY),
        (OLD[0].replace("\n", "\r\n"), "old", SUBSCRIPTION),
        (None, "missing", None),
        ("", "changed", None),
        (EDITED, "changed", None),
        (with_api_key(OLD[2]).replace("--max-turns 30", "--max-turns 5"), "changed", API_KEY),
        (OLD[2].replace("--max-turns 30", "--max-turns 5"), "changed", SUBSCRIPTION),
        (TEMPLATE.replace("    steps:", "  steps:"), "changed", None),  # indentation
        (TEMPLATE.replace("\n\n", "\n"), "changed", None),
        (ONE_KEY.replace(OAUTH_LINE, "anthropic_api_key: sk-ant-open"), "changed", None),
        # Both keys: nobody has chosen the paid one.
        (ONE_KEY.replace(OAUTH_LINE, f"{OAUTH_LINE}\n          {API_KEY_LINE}"), "changed", None),
    ],
)
def test_comparison(content, kind, auth):
    assert identify(content) == (kind, auth)


def test_every_version_is_known():
    """Changed the template? Add its fingerprint to VERSIONS and the old file to old_workflows."""
    assert [fingerprint(c) for c in [*OLD, TEMPLATE]] == list(VERSIONS)
    assert [fingerprint(with_api_key(c)) for c in OLD] == list(VERSIONS[:-1])


# --- One click ----------------------------------------------------------------------------


async def test_setup_from_start_to_ready(client, github, agent):
    nothing = {"public": True, "pr_number": None, "pr_url": None, "reason": None}
    providers = [
        {"id": p.id, "auth": p.keys[0].auth, "ready": False, "problem": None} for p in PROVIDERS
    ]
    fresh = {"state": "not_connected", "providers": providers, **nothing}
    assert (await client.get(agent)).json() == fresh
    assert (await post(client, f"{agent}/confirm")).status_code == 409

    created = await post(client, agent)
    assert created.status_code == 200
    assert created.json() == fresh | {"state": "needs_token"}
    assert github.workflows == {"trunk": TEMPLATE, "pass/setup": TEMPLATE}
    assert github.setup_pulls == {50: "merged"}
    assert [m["merge_method"] for m in github.merges] == ["squash"]

    assert (await post(client, f"{agent}/confirm")).json()["state"] == "ready"
    assert (await post(client, f"{agent}/confirm")).json()["state"] == "ready"
    assert await state(client, agent) == "ready"

    # Nothing left to do: no new branch or pull request.
    assert (await post(client, agent)).json()["state"] == "ready"
    assert github.setup_pulls == {50: "merged"}


async def test_two_clicks_at_once_open_one_pull_request(client, github, agent):
    answers = await asyncio.gather(*(post(client, agent) for _ in range(4)))
    assert [a.json()["state"] for a in answers] == ["needs_token"] * 4
    assert github.setup_pulls == {50: "merged"}


@pytest.mark.parametrize(
    "settings, method",
    [
        ({"allow_squash_merge": True, "allow_merge_commit": True}, "squash"),
        ({"allow_squash_merge": False, "allow_merge_commit": True}, "merge"),
        ({"allow_squash_merge": False, "allow_merge_commit": False}, "rebase"),
    ],
)
async def test_the_repository_says_how_to_merge(client, github, agent, settings, method):
    github.repo_settings = settings
    assert (await post(client, agent)).json()["state"] == "needs_token"
    assert [m["merge_method"] for m in github.merges] == [method]


async def test_merging_is_tried_again(client, github, agent, pauses):
    """A new pull request cannot be merged at once, and an answer can get lost."""
    not_yet = httpx.Response(405, json={"message": "Pull Request is not mergeable"})
    github.merge_answers = [not_yet, httpx.Response(502), httpx.ReadTimeout("no answer")]
    assert (await post(client, agent)).json()["state"] == "needs_token"
    assert github.setup_pulls == {50: "merged"} and len(github.merges) == 1
    assert pauses == [2.5, 2.5]


async def test_setup_from_scratch_asks_for_the_token_again(client, github, agent):
    github.workflows["trunk"] = TEMPLATE
    await post(client, f"{agent}/confirm")
    github.workflows["trunk"] = None
    assert (await post(client, agent)).json()["state"] == "needs_token"


# --- GitHub does not let Pass merge -------------------------------------------------------

CHECKS = "Required status check “build” is expected."


async def test_protected_branch(client, github, agent, pauses):
    github.protected = CHECKS
    answer = (await post(client, agent)).json()
    assert (answer["state"], answer["reason"]) == ("blocked", CHECKS)
    assert answer["pr_url"] == "https://github.com/octocat/a/pull/50"
    assert sum(pauses) == 15
    assert github.workflows["trunk"] is None

    later = (await client.get(agent)).json()
    assert (later["state"], later["pr_number"], later["reason"]) == ("blocked", 50, None)

    # Trying again goes on with the same pull request, whose checks may be done by now.
    assert (await post(client, agent)).json()["pr_number"] == 50
    github.protected = ""
    assert (await post(client, agent)).json()["state"] == "needs_token"
    assert github.setup_pulls == {50: "merged"}


async def test_the_user_can_merge_it_too(client, github, agent):
    github.protected = CHECKS
    await post(client, agent)
    github.end_setup_pull("merged")
    assert await state(client, agent) == "needs_token"


async def test_closed_pull_request_can_be_opened_anew(client, github, agent):
    github.protected = CHECKS
    await post(client, agent)
    github.end_setup_pull("closed")
    github.workflows["pass/setup"] = "left from last time"
    assert await state(client, agent) == "not_connected"

    github.protected = ""
    assert (await post(client, agent)).json()["state"] == "needs_token"
    assert github.setup_pulls == {50: "closed", 51: "merged"}
    assert github.workflows["trunk"] == TEMPLATE


@pytest.mark.parametrize("what", ["another file", "other content", "older file"])
async def test_nothing_else_is_merged(client, github, agent, what):
    """Somebody has pushed to Pass's branch while its pull request was waiting."""
    github.protected = CHECKS
    await post(client, agent)
    github.setup_sha = "pushed-later"
    if what == "another file":
        github.setup_files = [WORKFLOW_PATH, "package.json"]
    else:
        pushed = EDITED if what == "other content" else OLD[-1]
        github.workflows["pass/setup"] = pushed

    github.protected = ""
    assert (await post(client, agent)).json()["state"] == "needs_token"
    assert github.setup_pulls == {50: "closed", 51: "merged"}
    assert github.merges[0]["sha"] == "setup-sha-1"
    assert github.workflows["trunk"] == TEMPLATE


# --- A file that is there already ---------------------------------------------------------


@pytest.mark.parametrize("content", OLD)
async def test_older_file_of_ours_is_no_obstacle(client, github, agent, content):
    github.workflows["trunk"] = content
    assert await state(client, agent) == "needs_token"
    assert (await post(client, f"{agent}/confirm")).json()["state"] == "ready"
    assert github.setup_pulls == {}  # it is updated before the next run


async def test_changed_file_is_replaced_only_on_request(client, github, agent):
    github.workflows["trunk"] = TEMPLATE
    await post(client, f"{agent}/confirm")
    github.workflows["trunk"] = EDITED
    assert await state(client, agent) == "changed"
    assert (await post(client, agent)).json()["state"] == "changed"
    assert github.setup_pulls == {} and github.workflows == {"trunk": EDITED}

    assert (await post(client, f"{agent}?replace=true")).json()["state"] == "ready"  # same token
    assert github.workflows["trunk"] == TEMPLATE


async def test_open_pull_request_is_no_consent_to_replace(client, github, agent):
    """The user has changed the file after Pass's pull request got stuck."""
    github.workflows["trunk"], github.protected = OLD[2], CHECKS
    await post(client, agent)
    github.workflows["trunk"], github.protected = EDITED, ""
    answer = (await post(client, agent)).json()
    assert (answer["state"], answer["pr_number"]) == ("changed", 50)
    assert github.workflows["trunk"] == EDITED


async def test_api_key_clients_keep_their_key(client, github, agent):
    """The new file can use either of Claude's keys, so Pass remembers which one the old file used."""
    github.workflows["trunk"] = with_api_key(OLD[1])
    assert (await provider(client, agent, "claude"))["auth"] == API_KEY
    assert (await post(client, agent)).json()["state"] == "needs_token"
    assert github.workflows["trunk"] == TEMPLATE
    assert (await provider(client, agent, "claude"))["auth"] == API_KEY

    await post(client, f"{agent}/confirm")  # does not say which: the one that is in use
    assert (await provider(client, agent, "claude"))["auth"] == API_KEY


# --- A key for each provider --------------------------------------------------------------


async def provider(client, url: str, name: str) -> dict:
    return next(p for p in (await client.get(url)).json()["providers"] if p["id"] == name)


async def confirm(client, url: str, **body):
    return await client.post(f"{url}/confirm", json=body, headers=ORIGIN)


@pytest.mark.parametrize("name", [p.id for p in PROVIDERS])
async def test_one_provider_is_enough(client, github, agent, name):
    github.workflows["trunk"] = TEMPLATE
    assert await state(client, agent) == "needs_token"
    answer = (await confirm(client, agent, provider=name)).json()
    assert answer["state"] == "ready"
    assert [p["id"] for p in answer["providers"] if p["ready"]] == [name]
    assert (await client.get(agent)).json() == answer


async def test_claude_goes_with_the_key_that_was_chosen(client, github, agent):
    github.workflows["trunk"] = TEMPLATE
    assert (await provider(client, agent, "claude"))["auth"] == SUBSCRIPTION
    for auth in (API_KEY, SUBSCRIPTION):
        await confirm(client, agent, provider="claude", auth=auth)
        assert (await provider(client, agent, "claude"))["auth"] == auth


@pytest.mark.parametrize(
    "body",
    [{"provider": "grok"}, {"provider": "openai", "auth": "subscription"}, {"auth": "sk-ant-x"}],
)
async def test_unknown_keys_are_refused(client, github, agent, body):
    github.workflows["trunk"] = TEMPLATE
    assert (await confirm(client, agent, **body)).status_code == 422
    assert await state(client, agent) == "needs_token"


async def test_the_list_of_models(client, github):
    assert (await client.get("/agents")).status_code == 401
    await log_in(client, github)
    found = (await client.get("/agents")).json()
    assert [p["id"] for p in found["providers"]] == ["claude", "openai", "gemini"]
    levels = [e["id"] for e in found["efforts"]]
    for p in found["providers"]:
        assert 2 <= len(p["models"]) <= 3
        assert p["model"] in [m["id"] for m in p["models"]]
        for m in p["models"]:
            assert m["efforts"] == [e for e in levels if e in m["efforts"]]  # in order
            assert m["effort"] in (m["efforts"] or [""])
        for key in p["keys"]:
            assert f"secrets.{key['secret']}" in TEMPLATE


# --- Refusals -----------------------------------------------------------------------------


async def test_missing_workflows_permission_is_explained(client, github, agent):
    github.workflows_allowed = False
    response = await post(client, agent)
    assert response.status_code == 403
    assert "Workflows permission" in response.json()["detail"]
    assert await state(client, agent) == "not_connected"

    github.workflows_allowed = True  # the branch from the first try is in the way of nothing
    assert (await post(client, agent)).json()["state"] == "needs_token"


async def test_only_the_owner_reaches_the_agent(client, github, agent, monkeypatch):
    assert (await client.post(agent)).status_code == 403  # no Origin
    monkeypatch.setattr(get_settings(), "allowed_github_logins", "octocat,anna")
    await switch_user(client, github, "anna", 77)
    github.calls.clear()
    for response in (
        await client.get(agent),
        await post(client, agent),
        await post(client, f"{agent}/confirm"),
    ):
        assert response.status_code == 404
    assert github.calls == []
    client.cookies.clear()
    assert (await client.get(agent)).status_code == 401


async def test_private_repositories_are_not_called_public(client, github):
    github.installations["octocat"] = {1: [repo(10, "octocat/a", branch="trunk", private=True)]}
    await log_in(client, github)
    site_id = (await connect(client)).json()["id"]
    assert (await client.get(f"/sites/{site_id}/agent")).json()["public"] is False
