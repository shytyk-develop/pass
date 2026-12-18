"""Grok coding agent via OpenAI-compatible xAI API + tool calling."""
from __future__ import annotations

import json
import logging
import posixpath
from collections.abc import Awaitable, Callable
from typing import Any

from openai import AsyncOpenAI

from app.config import get_settings
from app.github import GitHubClient

logger = logging.getLogger("pass.agent")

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
            "name": "edit_file",
            "description": (
                "Change part of an existing file: replaces old_text with new_text and keeps the "
                "rest. Read the file first. Changes stay in memory until finish."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old_text": {
                        "type": "string",
                        "description": (
                            "Exact text from the file, whitespace included. Must occur once; "
                            "add surrounding lines to make it unique, or set replace_all."
                        ),
                    },
                    "new_text": {"type": "string"},
                    "replace_all": {
                        "type": "boolean",
                        "description": "Replace every occurrence. Default false.",
                    },
                },
                "required": ["path", "old_text", "new_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Create a new file with its complete content. Refused for files that already "
                "exist: use edit_file for those. Changes stay in memory until finish."
            ),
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


class EditError(ValueError):
    """An edit that was not applied. The message goes back to the model."""


def _clean_path(value: Any) -> str:
    """Repo-relative path, so ./app/x.css and /app/x.css count as the existing app/x.css."""
    path = posixpath.normpath(str(value or "").strip()).lstrip("/")
    if path in ("", ".") or path.startswith("../") or path == "..":
        raise EditError("path must name a file in the repository")
    return path


def _apply_edit(content: str, args: dict[str, Any]) -> str:
    old, new = args.get("old_text"), args.get("new_text")
    if not isinstance(old, str) or not old or not isinstance(new, str):
        raise EditError("old_text (not empty) and new_text are required")
    if old == new:
        raise EditError("old_text and new_text are the same")
    count = content.count(old)
    if count == 0:
        raise EditError("old_text was not found; read the file and copy the text exactly")
    if count > 1 and args.get("replace_all") is not True:
        raise EditError(
            f"old_text occurs {count} times; add surrounding lines or set replace_all"
        )
    return content.replace(old, new)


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
        "Use tools only: read_file, edit_file, write_file, finish.\n"
        "Change existing files with edit_file. write_file only creates new files.\n"
        "Change only what the user asked for. Prefer small, correct edits.\n"
        "When finished, call finish(summary).\n\n"
        f"Repository files:\n{paths_preview}\n\n"
        f"Current {page_tsx_path}:\n```tsx\n{page_tsx}\n```"
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_request},
    ]

    existing = set(file_paths)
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
                        "content": "Use edit_file for edits, then call finish(summary).",
                    }
                )
                continue
            break

        edit_failed = False
        for tc in tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
                if not isinstance(args, dict):
                    raise EditError("arguments must be a JSON object")

                if name == "read_file":
                    path = _clean_path(args.get("path"))
                    await on_event("agent-1", f"Read {path}", "info")
                    if path in pending:
                        content = pending[path]
                    else:
                        content, _ = await gh.read_file(path, ref=branch)
                    result = content if content != "" else "(empty or missing file)"
                elif name == "edit_file":
                    path = _clean_path(args.get("path"))
                    if path in pending:
                        content = pending[path]
                    elif path in existing:
                        content, _ = await gh.read_file(path, ref=branch)
                    else:
                        raise EditError(f"{path} does not exist; create it with write_file")
                    pending[path] = _apply_edit(content, args)
                    await on_event("agent-1", f"Edit {path}", "info")
                    result = f"ok: edited {path}"
                elif name == "write_file":
                    path = _clean_path(args.get("path"))
                    content = args.get("content")
                    if path in existing:
                        # Models tend to send only the changed part, which would wipe the rest.
                        raise EditError(f"{path} already exists; change it with edit_file")
                    if not isinstance(content, str):
                        raise EditError("content is required")
                    pending[path] = content
                    await on_event("agent-1", f"Edit {path}", "info")
                    result = f"ok: created {path} ({len(content)} chars)"
                elif name == "finish" and edit_failed:
                    result = "error: not finished, an edit in this step failed; fix it first"
                elif name == "finish":
                    summary = str(args.get("summary") or "Done")
                    finished = True
                    await on_event("agent-1", f"Finish · {summary}", "info")
                    result = "ok"
                else:
                    result = f"unknown tool: {name}"
            except (EditError, json.JSONDecodeError) as exc:
                edit_failed = edit_failed or name in ("edit_file", "write_file")
                logger.info("Tool call %s refused: %s", name, exc)
                result = f"error: {exc}"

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
