import asyncio
from pathlib import Path

import pytest

from app import agent_setup
from app.agent_setup import API_KEY_SECRET, OAUTH_SECRET, WORKFLOWS, secret_of
from app.config import get_settings
from tests.conftest import log_in, repo
from tests.test_sites import ORIGIN, connect, switch_user

pytestmark = pytest.mark.anyio

TEMPLATE = (Path(agent_setup.__file__).parent / "templates" / "pass-agent.yml").read_text()
OAUTH_LINE = "claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"
API_KEY_LINE = "anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}"


@pytest.fixture
async def agent(client, github) -> str:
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


# --- Comparing with the template ----------------------------------------------------------


@pytest.mark.parametrize(
    "content, secret",
    [
        (TEMPLATE, OAUTH_SECRET),
        (TEMPLATE.replace("\n", "\r\n"), OAUTH_SECRET),
        (TEMPLATE.replace("\n", " \t\n") + "\n\n", OAUTH_SECRET),
        (TEMPLATE.rstrip("\n"), OAUTH_SECRET),
        (TEMPLATE.replace(OAUTH_LINE, API_KEY_LINE), API_KEY_SECRET),
        (TEMPLATE.replace(OAUTH_LINE, API_KEY_LINE).replace("\n", "\r\n"), API_KEY_SECRET),
        ("", None),
        (TEMPLATE.replace("--max-turns 30", "--max-turns 300"), None),
        (TEMPLATE.replace("    steps:", "  steps:"), None),  # indentation means something
        (TEMPLATE.replace("\n\n", "\n"), None),
        (TEMPLATE.replace(OAUTH_LINE, "anthropic_api_key: sk-ant-in-the-open"), None),
        (TEMPLATE.replace(OAUTH_LINE, f"{OAUTH_LINE}\n          {API_KEY_LINE}"), None),
    ],
)
def test_comparison(content, secret):
    assert secret_of(content) == secret


# --- From “not connected” to “ready” ------------------------------------------------------


async def test_setup_from_start_to_ready(client, github, agent):
    assert (await client.get(agent)).json() == {
        "state": "not_connected",
        "outdated": False,
        "secret_name": OAUTH_SECRET,
        "problem": None,
        "public": True,
        "pr_number": None,
        "pr_url": None,
    }

    created = await post(client, agent)
    assert created.status_code == 200
    assert created.json() == {
        "state": "waiting_merge",
        "outdated": False,
        "secret_name": OAUTH_SECRET,
        "problem": None,
        "public": True,
        "pr_number": 50,
        "pr_url": "https://github.com/octocat/a/pull/50",
    }
    assert github.workflows == {"trunk": None, "pass/setup": TEMPLATE}
    assert (await client.get(agent)).json() == created.json()
    assert (await post(client, f"{agent}/confirm")).status_code == 409  # not merged yet

    github.end_setup_pull("merged")
    assert await state(client, agent) == "needs_token"
    assert (await post(client, f"{agent}/confirm")).json()["state"] == "ready"
    assert (await post(client, f"{agent}/confirm")).json()["state"] == "ready"
    assert await state(client, agent) == "ready"

    # Nothing left to do: no new branch or pull request.
    assert (await post(client, agent)).json()["state"] == "ready"
    assert github.setup_pulls == {50: "merged"}


async def test_asking_again_keeps_the_pull_request(client, github, agent):
    first = await post(client, agent)
    assert (await post(client, agent)).json() == first.json()
    assert github.setup_pulls == {50: "open"}


async def test_two_clicks_at_once_open_one_pull_request(client, github, agent):
    answers = await asyncio.gather(*(post(client, agent) for _ in range(4)))
    assert [a.json()["pr_number"] for a in answers] == [50] * 4
    assert github.setup_pulls == {50: "open"}


async def test_closed_pull_request_can_be_opened_anew(client, github, agent):
    await post(client, agent)
    github.end_setup_pull("closed")
    github.workflows["pass/setup"] = "left from last time"
    assert await state(client, agent) == "not_connected"

    assert (await post(client, agent)).json()["pr_number"] == 51
    assert github.setup_pulls == {50: "closed", 51: "open"}
    assert github.workflows["pass/setup"] == TEMPLATE


async def test_changed_file_is_updated_and_keeps_the_token(client, github, agent):
    github.workflows["trunk"] = TEMPLATE
    await post(client, f"{agent}/confirm")
    github.workflows["trunk"] = TEMPLATE.replace("--max-turns 30", "--max-turns 5")
    changed = (await client.get(agent)).json()
    assert (changed["state"], changed["outdated"]) == ("not_connected", True)

    await post(client, agent)
    github.end_setup_pull("merged")
    assert github.workflows["trunk"] == TEMPLATE
    assert await state(client, agent) == "ready"


async def test_setup_from_scratch_asks_for_the_token_again(client, github, agent):
    github.workflows["trunk"] = TEMPLATE
    await post(client, f"{agent}/confirm")
    github.workflows["trunk"] = None
    await post(client, agent)
    github.end_setup_pull("merged")
    assert await state(client, agent) == "needs_token"


async def test_api_key_clients_keep_their_key(client, github, agent):
    with_key = WORKFLOWS[API_KEY_SECRET]
    github.workflows["trunk"] = with_key
    found = (await client.get(agent)).json()
    assert (found["state"], found["secret_name"]) == ("needs_token", API_KEY_SECRET)

    github.workflows["trunk"] = with_key.replace("--max-turns 30", "--max-turns 5")
    await post(client, agent)
    assert github.workflows["pass/setup"] == with_key


# --- Refusals -----------------------------------------------------------------------------


async def test_missing_workflows_permission_is_explained(client, github, agent):
    github.workflows_allowed = False
    response = await post(client, agent)
    assert response.status_code == 403
    assert "Workflows permission" in response.json()["detail"]
    assert await state(client, agent) == "not_connected"

    github.workflows_allowed = True  # the branch from the first try is in the way of nothing
    assert (await post(client, agent)).json()["state"] == "waiting_merge"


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
