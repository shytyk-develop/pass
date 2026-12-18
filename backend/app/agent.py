"""Grok coding agent via OpenAI-compatible xAI API + tool calling."""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from openai import AsyncOpenAI

from app.config import get_settings
from app.github import GitHubClient

MAX_STEPS = 12


def _xai_error(exc: Exception) -> str:
    """xAI's own reason, e.g. `402 personal-team-blocked:spending-limit: You have run out of credits…`.

    The OpenAI SDK keeps only `error` from xAI's body and drops `code`, and its message is
    often just "Error code: 402", so read the raw response when there is one.
    """
    response = getattr(exc, "response", None)
    if response is not None:
        try:
            data = response.json()
        except Exception:
            data = None
        if isinstance(data, dict):
            text = data.get("error") or data.get("message")
            if isinstance(text, dict):
                text = text.get("message")
            code = data.get("code")
            if text:
                return f"{response.status_code} {code}: {text}" if code else f"{response.status_code}: {text}"
    body = getattr(exc, "body", None)
    if isinstance(body, str) and body:
        return body
    if isinstance(body, dict) and (body.get("error") or body.get("message")):
        return str(body.get("error") or body.get("message"))
    return getattr(exc, "message", None) or str(exc)

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file from the working branch.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write or replace a file. Changes stay in memory until finish.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "Done editing. Summarize what changed.",
            "parameters": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
            },
        },
    },
]

EventFn = Callable[[str, str, str], Awaitable[None]]  # source, text, level


async def run_stub_agent(
    *,
    user_request: str,
    branch: str,
    gh: GitHubClient,
    on_event: EventFn,
) -> tuple[dict[str, str], str]:
    """Local deterministic agent for smoke tests when xAI credits are unavailable."""
    await on_event("pass", "PASS_AGENT_STUB=1 · skipping Grok", "info")
    path = "content/site.ts"
    await on_event("agent-1", f"Read {path}", "info")
    content, _ = await gh.read_file(path, ref=branch)
    if not content:
        raise RuntimeError(f"stub: missing {path}")
    old = 'export const headerButton: Link = { label: "Buy", href: "#buy" };'
    new = 'export const headerButton: Link = { label: "Book a table", href: "#book" };'
    if old not in content:
        # still try a looser replace
        if 'label: "Buy"' in content and "headerButton" in content:
            content = content.replace(
                'export const headerButton: Link = { label: "Buy", href: "#buy" };',
                new,
                1,
            )
        elif "Book a table" in content:
            await on_event("agent-1", "Finish · already present", "info")
            return {}, "Book a table button already present"
        else:
            raise RuntimeError("stub: could not find headerButton Buy label to replace")
    else:
        content = content.replace(old, new, 1)
    await on_event("agent-1", f"Edit {path}", "info")
    summary = "Changed header button label to Book a table"
    await on_event("agent-1", f"Finish · {summary}", "info")
    return {path: content}, summary


async def run_grok_agent(
    *,
    user_request: str,
    branch: str,
    gh: GitHubClient,
    file_paths: list[str],
    page_tsx: str,
    page_tsx_path: str,
    on_event: EventFn,
) -> tuple[dict[str, str], str]:
    """Run tool loop. Returns (pending_writes path→content, finish_summary)."""
    settings = get_settings()
    if settings.pass_agent_stub:
        return await run_stub_agent(
            user_request=user_request, branch=branch, gh=gh, on_event=on_event
        )
    if not settings.xai_api_key:
        raise RuntimeError("XAI_API_KEY is not set")

    client = AsyncOpenAI(api_key=settings.xai_api_key, base_url="https://api.x.ai/v1")
    pending: dict[str, str] = {}
    summary = ""

    paths_preview = "\n".join(file_paths[:400])
    if len(file_paths) > 400:
        paths_preview += f"\n… ({len(file_paths) - 400} more)"

    system = (
        "You are Pass, a careful coding agent that edits a Next.js site on a draft Git branch.\n"
        "Use tools only: read_file, write_file, finish.\n"
        "Change only what the user asked for. Prefer small, correct edits.\n"
        "When finished, call finish(summary).\n\n"
        f"Repository files:\n{paths_preview}\n\n"
        f"Current {page_tsx_path}:\n```tsx\n{page_tsx}\n```"
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_request},
    ]

    finished = False
    for step in range(MAX_STEPS):
        await on_event("pass", f"Agent step {step + 1}/{MAX_STEPS}", "info")
        try:
            response = await client.chat.completions.create(
                model=settings.grok_model,
                messages=messages,
                tools=TOOLS,
                tool_choice="auto",
            )
        except Exception as exc:
            # Surface xAI billing / model errors clearly in request events.
            raise RuntimeError(f"Grok API error ({settings.grok_model}): {_xai_error(exc)}") from exc
        choice = response.choices[0].message
        tool_calls = list(choice.tool_calls or [])

        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": choice.content or "",
        }
        if tool_calls:
            assistant_msg["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments or "{}",
                    },
                }
                for tc in tool_calls
            ]
        messages.append(assistant_msg)

        if not tool_calls:
            if step < MAX_STEPS - 1:
                messages.append(
                    {
                        "role": "user",
                        "content": "Use write_file for edits, then call finish(summary).",
                    }
                )
                continue
            break

        for tc in tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}

            if name == "read_file":
                path = str(args.get("path") or "")
                await on_event("agent-1", f"Read {path}", "info")
                if path in pending:
                    content = pending[path]
                else:
                    content, _ = await gh.read_file(path, ref=branch)
                result = content if content != "" else "(empty or missing file)"
            elif name == "write_file":
                path = str(args.get("path") or "")
                content = str(args.get("content") or "")
                pending[path] = content
                await on_event("agent-1", f"Edit {path}", "info")
                result = f"ok: staged {path} ({len(content)} chars)"
            elif name == "finish":
                summary = str(args.get("summary") or "Done")
                finished = True
                await on_event("agent-1", f"Finish · {summary}", "info")
                result = "ok"
            else:
                result = f"unknown tool: {name}"

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result[:100_000],
                }
            )

        if finished:
            break

    if not finished and not pending:
        raise RuntimeError("Agent finished without edits or finish()")
    if not summary:
        summary = f"Updated {', '.join(pending.keys()) or 'nothing'}"
    return pending, summary
