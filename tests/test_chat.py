from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as test_client:
        yield test_client


async def post_chat(
    client: AsyncClient,
    *,
    message: str = "hello",
    provider_order: list[str] | None = None,
    stream: bool = False,
):
    return await client.post(
        "/chat",
        json={
            "message": message,
            "provider_order": provider_order or ["alpha", "beta"],
            "stream": stream,
        },
    )


def parse_sse_events(raw: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for block in raw.strip().split("\n\n"):
        event_name = None
        event_data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line.removeprefix("event: ")
            if line.startswith("data: "):
                event_data = json.loads(line.removeprefix("data: "))
        if event_name and event_data is not None:
            events.append({"event": event_name, "data": event_data})
    return events


@pytest.mark.parametrize(
    ("provider_order", "expected_provider", "expected_attempted"),
    [
        (["alpha", "beta"], "alpha", ["alpha"]),
        (["beta"], "beta", ["beta"]),
    ],
)
async def test_non_streaming_success(
    client: AsyncClient,
    provider_order: list[str],
    expected_provider: str,
    expected_attempted: list[str],
):
    response = await post_chat(client, provider_order=provider_order)

    assert response.status_code == 200
    assert response.json() == {
        "provider_used": expected_provider,
        "response": f"Hello from {expected_provider}: hello",
        "attempted_providers": expected_attempted,
    }


async def test_non_streaming_falls_back_to_next_provider(client: AsyncClient):
    response = await post_chat(client, message="please failalpha only")

    assert response.status_code == 200
    assert response.json() == {
        "provider_used": "beta",
        "response": "Hello from beta: please failalpha only",
        "attempted_providers": ["alpha", "beta"],
    }


async def test_non_streaming_returns_502_when_all_providers_fail(client: AsyncClient):
    response = await post_chat(client, message="failalpha and failbeta")

    assert response.status_code == 502
    assert response.json() == {
        "error": "All providers failed",
        "attempted_providers": ["alpha", "beta"],
        "details": [
            {"provider": "alpha", "error": "simulated failure"},
            {"provider": "beta", "error": "simulated failure"},
        ],
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"message": "", "provider_order": ["alpha"], "stream": False},
        {"message": "   ", "provider_order": ["alpha"], "stream": False},
        {"message": "hello", "provider_order": [], "stream": False},
        {"message": "hello", "provider_order": [""], "stream": False},
    ],
)
async def test_rejects_invalid_request_shapes(client: AsyncClient, payload: dict[str, Any]):
    response = await client.post("/chat", json=payload)

    assert response.status_code == 400
    assert response.json()["error"] == "Invalid request"
    assert response.json()["details"]


async def test_rejects_unknown_provider(client: AsyncClient):
    response = await post_chat(client, provider_order=["gamma"])

    assert response.status_code == 400
    assert response.json() == {"error": "Unknown provider(s): gamma"}


async def test_rejects_malformed_json(client: AsyncClient):
    response = await client.post(
        "/chat",
        content=b"not json",
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json()["error"] == "Invalid request"


async def test_streaming_success_includes_metadata_chunks_and_done(client: AsyncClient):
    async with client.stream(
        "POST",
        "/chat",
        json={
            "message": "stream please",
            "provider_order": ["alpha", "beta"],
            "stream": True,
        },
    ) as response:
        body = (await response.aread()).decode()

    events = parse_sse_events(body)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert events[0] == {
        "event": "metadata",
        "data": {"provider_used": "alpha", "attempted_providers": ["alpha"]},
    }
    assert [event["data"]["delta"] for event in events if event["event"] == "chunk"] == [
        "Hello ",
        "from alpha",
        ": stream please",
    ]
    assert events[-1] == {"event": "done", "data": {"provider_used": "alpha"}}


async def test_streaming_fallback_happens_before_response_starts(client: AsyncClient):
    async with client.stream(
        "POST",
        "/chat",
        json={
            "message": "failalpha stream please",
            "provider_order": ["alpha", "beta"],
            "stream": True,
        },
    ) as response:
        body = (await response.aread()).decode()

    events = parse_sse_events(body)

    assert response.status_code == 200
    assert events[0] == {
        "event": "metadata",
        "data": {
            "provider_used": "beta",
            "attempted_providers": ["alpha", "beta"],
        },
    }
    assert {"event": "chunk", "data": {"delta": "from beta"}} in events


async def test_streaming_returns_502_when_all_providers_fail(client: AsyncClient):
    response = await post_chat(client, message="failalpha and failbeta", stream=True)

    assert response.status_code == 502
    assert response.json()["error"] == "All providers failed"
    assert response.json()["attempted_providers"] == ["alpha", "beta"]
