"""Olostep on this computer. It answers in the forms of its documentation and counts what it would take credits for."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

KEY = "olostep_test_a1B2c3D4e5F6"
WRONG_KEY = {"object": "error", "code": "invalid_api_key", "status": 401, "detail": "The provided API key is invalid."}
WRONG_KEY_TOO = {"invalid_api_key": True, "message": "Your API key is invalid."}  # of the balance, with 402
NO_CREDITS = {"object": "error", "code": "credits_exhausted", "status": 402}
ENGINE = {
    "@olostep/google-ai-overview-results": "overview", "@olostep/google-aimode-results": "aimode", "@olostep/chatgpt-results": "chatgpt",
    "@olostep/google-search": "google",
}  # fmt: skip
NO_COUNTRY = {
    "object": "error", "id": "error_1", "code": "validation_error", "status": 400, "title": "Request validation failed",
    "errors": [{"field": "country", "message": "The specified nodeCountry is not available yet. The available values are: IT, US, RANDOM"}],
}  # fmt: skip

# When Google shows no overview.
NOT_SHOWN = {
    "url": "https://www.google.com/search?q=bean", "prompt": "bean", "answer_markdown": "", "sources": [], "text_blocks": [],
    "organic_results": [{"position": 1, "title": "Bean", "link": "https://www.google.com/goto?url=CAESd1", "snippet": "Coffee"}],
    "ads": [], "products": [], "places": [], "message": "no-ai-overview-found",
}  # fmt: skip

# The forms in which Olostep has really sent answers, with invented names, addresses and texts.
OVERVIEW = {
    "url": "https://www.google.com/search?q=Who%20is%20Bean", "prompt": "Who is Bean?",
    "answer_markdown": "Bean is a café in Utrecht.\n\nOpening hours\n\n- Weekdays: from eight.",
    "sources": [
        {"title": "Bean — Café", "url": "https://cafe.example/", "source": "Hosting", "index": 0, "original_goto_url": "https://www.google.com/goto?url=CAESb1"},
        {"title": "Cafés: 40+ places - Guide.example", "url": "https://www.google.com/goto?url=CAESa1", "source": "guide.example", "index": 1},
    ],
    "text_blocks": [{"type": "paragraph", "snippet": "Bean is a café in Utrecht."}, {"type": "list", "list": [{"type": "paragraph", "snippet": "Weekdays: from eight."}]}],
    "organic_results": [{"position": 1, "title": "Guide", "link": "https://www.google.com/goto?url=CAESa2", "snippet": "Forty cafés ...Read more"}],
    "ads": [], "products": [], "places": [],
}  # fmt: skip
AIMODE = {
    "prompt": "Who is Bean?",
    "answer_markdown": "Bean is [Highlight start] a café with a garden [Highlight end] in Utrecht. [1]\n\n- **Links:** A profile and a website (cafe.example). [1]",
    "sources": [{"url": "https://social.example/in/bean", "title": "Bean | Social", "description": "A café", "cited": True, "original_goto_url": "/goto?url=CAESc1"}],
    "text_blocks": [{"type": "text", "snippet": "Bean is [Highlight start] a café with a garden [Highlight end] in Utrecht.", "citations": [1]}],
}  # fmt: skip
CHATGPT = {
    "url": "https://chatgpt.com/?q=Who%20is%20Bean", "prompt": "Who is Bean?",
    "answer_markdown": "**Bean** has a site at [cafe.example](https://cafe.example/?utm_source=chatgpt.com).",
    "inline_references": [], "ads": [], "products": [], "locations": [], "map": [], "general_location": None,
    "sources": [
        {"url": "https://cafe.example/", "title": "Bean", "snippet": "", "cited": False, "date_published": None, "attribution": "cafe.example"},
        {"url": "https://social.example/dir/bean", "title": "Bean", "snippet": "", "cited": False, "date_published": None, "attribution": "social.example"},
    ],
    "network_search_calls": {"search_triggered": True}, "web_searched": True, "raw_response": "{\"events\": []}",
}  # fmt: skip


def results(*urls: str, **more: Any) -> dict[str, Any]:
    """A page of Google as the parser gives it."""
    organic = [{"title": f"Title {n}", "link": url, "position": n, "snippet": "A few words"} for n, url in enumerate(urls, 1)]
    return {"searchParameters": {"type": "search", "engine": "google", "q": "x"}, "organic": organic} | more


class FakeOlostep:
    """`pages`: search → its page. `answers`: (engine, question) → its page, or None for one that has failed.
    `first`: (method and beginning of a path, status, body) that come before the real answer, each once.
    A status of 0 breaks the connection off, after the work was done."""

    def __init__(self) -> None:
        self.pages: dict[str, Any] = {}
        self.answers: dict[tuple[str, str], Any] = {}
        self.first: list[tuple[str, int, Any]] = []
        self.credits: dict[str, Any] = {"credits": 500, "allow_usage": True}
        self.countries = ["NL", "US", "GB"]
        self.ready = True
        self.slow: set[str] = set()  # engines that are not ready, whatever the others are
        self.missing: set[str] = set()  # searches that fail from the customers' country
        self.goto: dict[str, str] = {}  # where Google's own links lead
        self.asked: list[tuple[str, str, Any]] = []
        self.kept: dict[str, Any] = {}  # by retrieve_id
        self.batches: dict[str, dict[str, Any]] = {}
        self.lock = Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None: ...

            def _any(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or "null")
                with fake.lock:
                    assert self.headers["authorization"] == (None if self.path.startswith("/goto") else f"Bearer {KEY}")
                    fake.asked.append((self.command, self.path, body))
                    status, answer, headers = fake.answer(self.command, self.path, body)
                if status == 0:
                    self.connection.close()
                    return
                text = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
                self.send_response(status)
                for name, value in {**headers, "content-length": str(len(text))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(text)

            do_GET = do_POST = _any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self) -> FakeOlostep:
        Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.server.shutdown()
        self.server.server_close()

    def paid(self) -> list[str]:
        """The batches that were asked for, in their order."""
        paths = [(path, body) for method, path, body in self.asked if method == "POST" and not path.endswith("/cancel")]
        return [ENGINE[body["parser"]["id"]] for _, body in paths]

    def answer(self, method: str, path: str, body: Any) -> tuple[int, Any, dict[str, str]]:
        for n, (what, status, said) in enumerate(self.first):
            if f"{method} {path}".startswith(what):
                del self.first[n]
                if status == 0:
                    self._real(method, path, body)
                headers = {"location": said} if 300 <= status < 400 else {}
                return status, {} if headers else said, headers
        place = self.goto.get(parse_qs(urlsplit(path).query)["url"][0]) if path.startswith("/goto") else None
        return *self._real(method, path, body), {"location": place} if place else {}

    def _keep(self, page: Any) -> str:
        name = f"r{len(self.kept)}_x"
        self.kept[name] = page
        return name

    def _real(self, method: str, path: str, body: Any) -> tuple[int, Any]:
        parts, asked = urlsplit(path), parse_qs(urlsplit(path).query)
        steps = parts.path.strip("/").split("/")
        if parts.path == "/goto":
            return 302 if asked["url"][0] in self.goto else 403, {}
        gone = 404, {"object": "error", "code": "not_found", "status": 404}
        if parts.path == "/user/credits/info":
            return 200, self.credits
        if parts.path == "/v1/countries":
            if asked["parser"] == ["@olostep/google-search"]:
                return 400, {"error": "Invalid parser"}
            return 200, {"countries": self.countries}
        if parts.path == "/v1/retrieve":
            name = asked["retrieve_id"][0]
            return (200, {"json_content": json.dumps(self.kept[name])}) if name in self.kept else gone
        if parts.path == "/v1/batches":
            engine, name = ENGINE[body["parser"]["id"]], f"batch_{len(self.batches)}"
            done, failed = [], []
            for item in body["items"]:
                question = unquote(parse_qs(urlsplit(item["url"]).query)["q"][0])
                other = {"answer_markdown": "Nobody I know", "sources": []}
                page = self.pages.get(question, results("https://a.example/")) if engine == "google" else self.answers.get((engine, question), other)
                page = None if engine == "google" and question in self.missing and "country" in body else page
                (failed if page is None else done).append({"custom_id": item["custom_id"], "retrieve_id": self._keep(page), "url": item["url"]})
            self.batches[name] = {"completed": done, "failed": failed, "engine": engine}
            return 200, {"id": name, "status": "in_progress", "credits_consumed": None}
        batch = self.batches.get(steps[2]) if len(steps) > 2 else None
        if batch is None:
            return gone
        if path.endswith("/cancel"):
            return 200, {"total_count": 2, "done_count": 0, "in_flight_count": 1, "canceled_count": 1}
        if len(steps) == 4:
            return 200, {"items": batch[asked["status"][0]]}
        if not self.ready or batch["engine"] in self.slow:
            return 200, {"id": steps[2], "status": "in_progress", "created": 1000, "credits_consumed": None}
        price = 1 if batch["engine"] == "google" else 3
        return 200, {"id": steps[2], "status": "completed", "created": 1000, "completed_at": 1027, "credits_consumed": price * len(batch["completed"])}
