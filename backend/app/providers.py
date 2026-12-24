"""Who can work on a site: the providers, their keys, models and effort levels.

This is the only list. The site reads it from GET /agents, and the server refuses what is not in it.
The workflow in the repositories knows the providers only, so a new model needs a change here alone.
"""
from __future__ import annotations

from dataclasses import dataclass

SUBSCRIPTION, API_KEY = "subscription", "api_key"

LOW, MEDIUM, HIGH, XHIGH, MAX = "low", "medium", "high", "xhigh", "max"

# The least is first.
EFFORTS = (
    {"id": LOW, "name": "Low", "hint": "quick and cheap"},
    {"id": MEDIUM, "name": "Medium", "hint": "most changes"},
    {"id": HIGH, "name": "High", "hint": "thinks longer"},
    {"id": XHIGH, "name": "xHigh", "hint": "hard tasks, slower"},
    {"id": MAX, "name": "Max", "hint": "as hard as it can, uses the most"},
)

UP_TO_HIGH = (LOW, MEDIUM, HIGH)
UP_TO_XHIGH = (*UP_TO_HIGH, XHIGH)
UP_TO_MAX = (*UP_TO_XHIGH, MAX)


@dataclass(frozen=True)
class Model:
    id: str  # what the provider's own tool takes
    name: str
    hint: str
    efforts: tuple[str, ...] = ()  # empty: the model has no such setting, and nobody is asked
    effort: str = ""  # unless another one is chosen


@dataclass(frozen=True)
class Key:
    """A secret in the user's repository. Pass knows its name and never its value."""

    auth: str
    secret: str
    name: str
    billing: str
    get_url: str | None = None
    note: str = ""  # what one should know before using it


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    agent: str  # who does the work, as the chat calls it
    keys: tuple[Key, ...]  # the first one is meant unless another one is chosen
    models: tuple[Model, ...]
    model: str  # the usual one

    def key(self, auth: str) -> Key | None:
        return next((k for k in self.keys if k.auth == auth), None)

    def find(self, model: str) -> Model | None:
        return next((m for m in self.models if m.id == model), None)


BILLED = "Billed to your API account"

PROVIDERS = (
    Provider(
        id="claude",
        name="Claude",
        agent="Claude",
        keys=(
            Key(SUBSCRIPTION, "CLAUDE_CODE_OAUTH_TOKEN", "Subscription", "Uses your Claude plan"),
            Key(
                API_KEY,
                "ANTHROPIC_API_KEY",
                "API key",
                BILLED,
                "https://platform.claude.com/settings/keys",
            ),
        ),
        # These names always lead to the latest model of the kind.
        models=(
            Model("haiku", "Haiku", "small edits", UP_TO_MAX, MEDIUM),
            Model("sonnet", "Sonnet", "most changes", UP_TO_MAX, MEDIUM),
            Model("opus", "Opus", "complex work, uses limits faster", UP_TO_MAX, MEDIUM),
        ),
        model="sonnet",
    ),
    Provider(
        id="openai",
        name="OpenAI",
        agent="Codex",
        keys=(
            Key(
                API_KEY, "OPENAI_API_KEY", "API key", BILLED, "https://platform.openai.com/api-keys"
            ),
        ),
        models=(
            Model("gpt-6-luna", "GPT-6 Luna", "small edits", UP_TO_MAX, MEDIUM),
            Model("gpt-6.2-sol", "GPT-6.2 Sol", "most changes", UP_TO_MAX, MEDIUM),
            Model("gpt-6.3-astra", "GPT-6.3 Astra", "complex work, costs more", UP_TO_MAX, MEDIUM),
        ),
        model="gpt-6.2-sol",
    ),
    Provider(
        id="gemini",
        name="Gemini",
        agent="Gemini",
        keys=(
            Key(
                API_KEY,
                "GEMINI_API_KEY",
                "API key",
                "Uses your Google API key. Paid models are billed to your account",
                "https://aistudio.google.com/apikey",
                "On the free tier, Google may use your code and requests to improve its products",
            ),
        ),
        models=(
            Model("gemini-helium", "Gemini Helium", "small edits", UP_TO_XHIGH, HIGH),
            Model("gemini-4-neon", "Gemini 4 Neon", "most changes, paid keys only", UP_TO_XHIGH, HIGH),
            Model(
                "gemini-4-carbon",
                "Gemini 4 Carbon",
                "complex work, paid keys only",
                UP_TO_HIGH,
                MEDIUM,
            ),
        ),
        model="gemini-4-neon",
    ),
)

BY_ID = {p.id: p for p in PROVIDERS}
CLAUDE = PROVIDERS[0]  # who worked before there was a choice


def agent_name(provider: str) -> str:
    known = BY_ID.get(provider)
    return known.agent if known else "The agent"
