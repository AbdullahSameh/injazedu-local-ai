"""Meta as the tests play it (CM-M2, FR-1559; specs/023 contracts/asking-meta.md G5,
contracts/sending.md M1, U). No automatic test calls the real one.

It takes the network's place below `httpx`, so everything above it is the real code: addresses,
headers, times, redirects and the reading of an answer. `calls` keeps every call. One to a server
that is not Meta's, or one that no test has planned, fails the test (`the_end`), also when the code
under test swallows the error.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

import httpx

GRAPH = "graph.facebook.com"
FILES = "lookaside.fbsbx.com"
SERVERS = (GRAPH, FILES)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "meta"


def example(group: str, name: str) -> Any:
    """One of Meta's documented examples, as a copy that a test may change."""
    return json.loads((FIXTURES / f"{group}.json").read_text())[name]


def examples(group: str) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((FIXTURES / f"{group}.json").read_text())
    return found


@dataclass(frozen=True)
class Call:
    method: str
    host: str
    path: str
    """Without the version."""
    query: dict[str, str]
    headers: dict[str, str]
    body: bytes

    @property
    def json(self) -> Any:
        return json.loads(self.body)

    @property
    def token(self) -> str | None:
        """The bearer token of the header."""
        given = self.headers.get("authorization", "")
        return given.removeprefix("Bearer ") or None


# --- What Meta can do ---


@dataclass(frozen=True)
class Raw:
    """Any answer: its status, its bytes, its headers."""

    status: int = 200
    content: bytes = b"{}"
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Refuse:
    """An error in Meta's form."""

    code: int
    status: int = 400
    details: str = "Details in plain words."
    more: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Slow:
    """The answer comes after so many seconds."""

    seconds: float
    then: Any = None


@dataclass(frozen=True)
class BreakOff:
    """The answer starts, and the line is cut after these bytes."""

    content: bytes = b'{"da'
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Dripping:
    """The answer begins at once, and its second half comes after so many seconds."""

    content: bytes
    seconds: float


@dataclass(frozen=True)
class Redirect:
    to: str


class NoConnection:
    """Nobody answers the door: nothing can have been sent."""


class Silence:
    """The call arrived, and no answer came in time."""


Answer = Any  # A dict or list is a good JSON answer; otherwise one of the above, an exception,
# or a function of the call that gives one of these.


class _Cut(httpx.AsyncByteStream):
    def __init__(self, content: bytes) -> None:
        self._content = content

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self._content
        raise httpx.ReadError("the line was cut")


class _Drops(httpx.AsyncByteStream):
    def __init__(self, answer: Dripping) -> None:
        self._answer = answer

    async def __aiter__(self) -> AsyncIterator[bytes]:
        middle = len(self._answer.content) // 2
        yield self._answer.content[:middle]
        await asyncio.sleep(self._answer.seconds)
        yield self._answer.content[middle:]


class ScriptedMeta(httpx.AsyncBaseTransport):
    """`on` plans the answers of one call. They are used one after the other, and the last one again
    and again."""

    def __init__(self) -> None:
        self.calls: list[Call] = []
        self.unplanned: list[str] = []
        self._plans: dict[tuple[str, str], list[Answer]] = {}

    def on(self, method: str, path: str, *answers: Answer) -> None:
        """`path` as in Meta's reference, without the version: `/123/messages`. For a file's own
        address it starts with the server: `lookaside.fbsbx.com/...`."""
        self._plans[method, path] = list(answers)

    def move(self, path: str, to: str, method: str = "GET") -> None:
        """What was planned for one address is the plan of another now."""
        self._plans[method, to] = self._plans.pop((method, path))

    def to(self, path: str, method: str | None = None) -> list[Call]:
        """The calls that ended so."""
        return [c for c in self.calls if c.path.endswith(path) and method in (None, c.method)]

    def the_end(self) -> None:
        assert not self.unplanned, f"calls that no test planned: {self.unplanned}"

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        path = request.url.path
        if host == GRAPH:
            _, version, rest = path.split("/", 2)
            assert version.startswith("v"), "a call without a version"
            path = f"/{rest}"
        call = Call(
            method=request.method,
            host=host,
            path=path,
            query=dict(parse_qsl(request.url.query.decode(), keep_blank_values=True)),
            headers={name.lower(): value for name, value in request.headers.items()},
            body=await request.aread(),
        )
        self.calls.append(call)
        plan = self._plans.get((call.method, path if host == GRAPH else f"{host}{path}"))
        if host not in SERVERS or not plan or request.url.scheme != "https":
            self.unplanned.append(f"{call.method} {host}{path}")  # Never the query: it has secrets.
            raise AssertionError("a call that no test planned")
        answer = plan.pop(0) if len(plan) > 1 else plan[0]
        return await self._play(answer, call, request)

    async def _play(self, answer: Answer, call: Call, request: httpx.Request) -> httpx.Response:
        if callable(answer) and not isinstance(answer, type):
            answer = answer(call)
        if isinstance(answer, Slow):
            await asyncio.sleep(answer.seconds)
            return await self._play({} if answer.then is None else answer.then, call, request)
        if isinstance(answer, Exception):
            raise answer
        if answer is NoConnection or isinstance(answer, NoConnection):
            raise httpx.ConnectError("no connection", request=request)
        if answer is Silence or isinstance(answer, Silence):
            raise httpx.ReadTimeout("no answer", request=request)
        if isinstance(answer, Refuse):
            error = {"message": f"(#{answer.code}) Refused", "type": "OAuthException",
                     "code": answer.code, "error_data": {"details": answer.details},
                     "fbtrace_id": "Az8or2yhqkZfEZ", **answer.more}  # fmt: skip
            return httpx.Response(answer.status, json={"error": error})
        if isinstance(answer, Redirect):
            return httpx.Response(302, headers={"location": answer.to})
        if isinstance(answer, BreakOff):
            return httpx.Response(200, headers=answer.headers, stream=_Cut(answer.content))
        if isinstance(answer, Dripping):
            return httpx.Response(200, stream=_Drops(answer))
        if isinstance(answer, Raw):
            # As a stream, which is what a real line gives: it can be read once.
            return httpx.Response(
                answer.status, headers=answer.headers, stream=httpx.ByteStream(answer.content)
            )
        # As Meta writes it, in ASCII: so an answer can also have half of a character.
        return httpx.Response(
            200, content=json.dumps(answer), headers={"content-type": "application/json"}
        )


Plan = Callable[[Call], Answer]
