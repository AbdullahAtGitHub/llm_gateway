from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from app.gateway import AllProvidersFailed, LLMGateway
from app.providers import default_provider_registry


pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def gateway() -> LLMGateway:
    return LLMGateway(default_provider_registry())


async def collect_chunks(chunks: AsyncIterator[str]) -> list[str]:
    return [chunk async for chunk in chunks]


async def test_complete_uses_first_successful_provider(gateway: LLMGateway):
    result = await gateway.complete("hello", ["alpha", "beta"])

    assert result.provider_used == "alpha"
    assert result.response == "Hello from alpha: hello"
    assert result.attempted_providers == ["alpha"]


async def test_complete_falls_back_after_provider_failure(gateway: LLMGateway):
    result = await gateway.complete("failalpha please", ["alpha", "beta"])

    assert result.provider_used == "beta"
    assert result.response == "Hello from beta: failalpha please"
    assert result.attempted_providers == ["alpha", "beta"]


async def test_complete_raises_with_failure_details_when_all_fail(gateway: LLMGateway):
    with pytest.raises(AllProvidersFailed) as exc_info:
        await gateway.complete("failalpha and failbeta", ["alpha", "beta"])

    assert exc_info.value.attempted_providers == ["alpha", "beta"]
    assert [
        {"provider": failure.provider, "error": failure.error}
        for failure in exc_info.value.details
    ] == [
        {"provider": "alpha", "error": "simulated failure"},
        {"provider": "beta", "error": "simulated failure"},
    ]


def test_validate_provider_order_rejects_unknown_provider(gateway: LLMGateway):
    with pytest.raises(ValueError, match="Unknown provider\\(s\\): gamma"):
        gateway.validate_provider_order(["alpha", "gamma"])


async def test_stream_selects_provider_before_returning_chunks(gateway: LLMGateway):
    result = await gateway.stream("failalpha hello", ["alpha", "beta"])

    assert result.provider_used == "beta"
    assert result.attempted_providers == ["alpha", "beta"]
    assert await collect_chunks(result.chunks) == [
        "Hello ",
        "from beta",
        ": failalpha hello",
    ]
