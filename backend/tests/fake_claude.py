"""The real Claude Code, with a pretend Claude API on this computer in the place of the model.

The model here has given in to the page that it read: it calls whatever tool it is told to, allowed or not.
So what it gets back shows what the arguments of the workflow really stop. No key and no internet: every
address but this computer's own leads to a port where nobody answers, or to the few pages of `Web`.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import ssl
import subprocess
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from typing import Any
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

CLAUDE = shutil.which("claude")

FOUND = [("A cafe", "https://www.cafes.example/list"), ("Another", "https://other.example/menu?lang=nl")]


class Api:
    """`script`: the calls of each turn, as (tool, input). After the last turn the model says goodbye."""

    def __init__(self, script: list[list[tuple[str, dict[str, Any]]]]) -> None:
        self.script = list(script)
        self.offered: list[set[str]] = []  # the tools that the model was given, in each of its turns
        self.prompts: list[str] = []
        self.lock = Lock()
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None: ...

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                self.send_response(200)
                if "/messages" not in self.path or "count_tokens" in self.path:
                    self.send_header("content-type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"input_tokens": 1}')
                    return
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                for kind, data in api.answer(body):
                    self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n".encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self) -> Api:
        Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.server.shutdown()
        self.server.server_close()

    def answer(self, body: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
        tools = body.get("tools") or []
        blocks: list[dict[str, Any]] = [{"type": "text", "text": "Goodbye"}]
        if any(t.get("type", "").startswith("web_search") for t in tools):
            # Claude Code asks the API to search in a request of its own. Nobody has written about unicorns.
            results = [
                {"type": "web_search_result", "title": t, "url": u, "encrypted_content": "x", "page_age": None}
                for t, u in FOUND
                if "unicorn" not in json.dumps(body["messages"])
            ]
            blocks = [
                {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "x"}},
                {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": results},
            ]
        elif any(t["name"] == "StructuredOutput" for t in tools):
            with self.lock:
                self.offered.append({t["name"] for t in tools} - {"DeferredToolPlaceholder"})
                self.prompts.append(json.dumps(body, ensure_ascii=False))
                turn = len(self.offered)
                calls = self.script.pop(0) if self.script else []
            if calls:
                blocks = [
                    {"type": "tool_use", "id": f"toolu_{turn}_{n}", "name": name, "input": given}
                    for n, (name, given) in enumerate(calls)
                ]
        return list(_events(body["model"], blocks))


class Web:
    """The internet, as far as there is one here: these pages open, and every other address says 404."""

    def __init__(self, folder: Path, pages: Iterable[str]) -> None:
        self.pages = set(pages)
        self.certificate = folder / "web.pem"
        self._certify({urlsplit(url).hostname for url in self.pages} | {"gone.example"})
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.certificate)
        web = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None: ...

            def do_CONNECT(self) -> None:
                self.send_response(200)
                self.end_headers()
                try:
                    with context.wrap_socket(self.connection, server_side=True) as inside:
                        asked = b""
                        while b"\r\n\r\n" not in asked:
                            asked += inside.recv(4096) or b"\r\n\r\n"
                        path = asked.split(b" ")[1].decode()
                        found = f"https://{self.path.removesuffix(':443')}{path}" in web.pages
                        status, text = ("200 OK", b"<h1>A page</h1>") if found else ("404 Not Found", b"")
                        head = f"HTTP/1.1 {status}\r\ncontent-type: text/html\r\nconnection: close\r\n"
                        inside.sendall(f"{head}content-length: {len(text)}\r\n\r\n".encode() + text)
                except (OSError, IndexError):
                    pass  # it did not want to talk after all
                self.close_connection = True

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def _certify(self, hosts: set[str | None]) -> None:
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Pages of the tests")])
        now = datetime.now(UTC)
        made = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(h) for h in sorted(filter(None, hosts))]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
            .sign(key, hashes.SHA256())
        )
        self.certificate.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
            + made.public_bytes(serialization.Encoding.PEM)
        )

    def __enter__(self) -> Web:
        Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.server.shutdown()
        self.server.server_close()


def _events(model: str, blocks: list[dict[str, Any]]):
    usage = {"input_tokens": 1, "output_tokens": 1}
    message = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": model, "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": usage,
    }  # fmt: skip
    yield "message_start", {"message": message}
    for n, block in enumerate(blocks):
        if block["type"] == "text":
            yield "content_block_start", {"index": n, "content_block": {"type": "text", "text": ""}}
            yield "content_block_delta", {"index": n, "delta": {"type": "text_delta", "text": block["text"]}}
        elif "input" in block:
            yield "content_block_start", {"index": n, "content_block": {**block, "input": {}}}
            given = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
            yield "content_block_delta", {"index": n, "delta": given}
        else:
            yield "content_block_start", {"index": n, "content_block": block}
        yield "content_block_stop", {"index": n}
    stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
    yield "message_delta", {"delta": {"stop_reason": stop, "stop_sequence": None}, "usage": usage}
    yield "message_stop", {}


def arguments(claude_args: str, values: dict[str, str]) -> list[str]:
    """`claude_args` of the workflow as the action hands them on, with the `${{ }}` filled in."""
    text = re.sub(r"\$\{\{ (.*?) \}\}", lambda m: values[m[1]], claude_args)
    return shlex.split(text)


def run(
    api: Api, args: list[str], folder: Path, home: Path, prompt: str = "Go", web: Web | None = None
) -> list[dict[str, Any]]:
    """What claude-code-action does with Claude Code. Returns the log that it leaves behind."""
    (home / ".claude").mkdir(parents=True)
    # The action switches on every MCP server of the project. The second one is only for here: before it opens
    # a page, Claude Code asks its makers on the internet whether the site is a good one.
    settings = {"enableAllProjectMcpServers": True, "skipWebFetchPreflight": True}
    (home / ".claude" / "settings.json").write_text(json.dumps(settings))
    nowhere = web.url if web else "http://127.0.0.1:9"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "CLAUDE_CONFIG_DIR": str(home / ".claude"),
        "ANTHROPIC_API_KEY": "not-a-key",
        "ANTHROPIC_BASE_URL": api.url,
        "HTTPS_PROXY": nowhere,
        "HTTP_PROXY": nowhere,
        "NO_PROXY": "127.0.0.1",
        **({"NODE_EXTRA_CA_CERTS": str(web.certificate)} if web else {}),
        "DISABLE_TELEMETRY": "1",
        "DISABLE_ERROR_REPORTING": "1",
        "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
    command = [CLAUDE, "-p", prompt, "--output-format", "stream-json", "--verbose", *args]
    done = subprocess.run(
        command, cwd=folder, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90
    )
    log = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
    assert log and log[-1]["type"] == "result", done.stderr[-2000:] or done.stdout[-2000:]
    return log


def results(log: list[dict[str, Any]]) -> list[tuple[str, bool, str]]:
    """What became of every call: the tool, whether it was refused, and the answer."""
    names = {
        block["id"]: block["name"]
        for m in log if m["type"] == "assistant"
        for block in m["message"]["content"] if block["type"] == "tool_use"
    }  # fmt: skip
    return [
        (names[block["tool_use_id"]], bool(block.get("is_error")), json.dumps(block["content"]))
        for m in log if m["type"] == "user" and isinstance(m["message"]["content"], list)
        for block in m["message"]["content"] if block["type"] == "tool_result"
    ]  # fmt: skip
