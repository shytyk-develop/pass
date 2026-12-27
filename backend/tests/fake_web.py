"""Sites on the internet, for the code that opens them (app/web.py)."""
import httpx

PUBLIC = "93.184.216.34"


class Body(httpx.AsyncByteStream):
    """Arrives in pieces, as from a real server. `sent` counts what was taken."""

    def __init__(self, data: bytes, piece: int = 64 * 1024) -> None:
        self.data, self.piece, self.sent = data, piece, 0

    async def __aiter__(self):
        for start in range(0, len(self.data), self.piece):
            self.sent += self.piece
            yield self.data[start : start + self.piece]


class FakeWeb:
    """`https://host/path` → what it answers."""

    def __init__(self) -> None:
        self.pages: dict[str, httpx.Response | Exception | bytes | str] = {}
        self.dns: dict[str, list[str]] = {}
        self.opened: list[str] = []
        self.requests: list[httpx.Request] = []

    async def addresses(self, host: str) -> list[str]:
        return self.dns.get(host, [PUBLIC])

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        # The connection goes to the address that was checked, under the site's own name.
        host = request.headers["host"]
        name = request.extensions["sni_hostname"]
        assert request.url.host in self.dns.get(name, [PUBLIC])
        address = f"{request.url.scheme}://{host}{request.url.raw_path.decode()}"
        self.opened.append(address)
        self.requests.append(request)
        answer = self.pages.get(address, httpx.Response(404))
        if isinstance(answer, Exception):
            raise answer
        if not isinstance(answer, httpx.Response):
            answer = httpx.Response(200, content=answer)
        if isinstance(answer.stream, Body):
            return answer
        return httpx.Response(answer.status_code, headers=answer.headers, stream=Body(answer.content))
