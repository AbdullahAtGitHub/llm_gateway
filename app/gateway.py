from __future__ import annotations

from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass

from app.providers import ChatProvider, ProviderError


@dataclass(frozen=True)
class ProviderFailure:
    provider: str
    error: str


@dataclass(frozen=True)
class ChatResult:
    provider_used: str
    response: str
    attempted_providers: list[str]


@dataclass(frozen=True)
class StreamResult:
    provider_used: str
    attempted_providers: list[str]
    chunks: AsyncIterator[str]


class AllProvidersFailed(Exception):
    def __init__(self, attempted_providers: list[str], details: list[ProviderFailure]):
        super().__init__("All providers failed")
        self.attempted_providers = attempted_providers
        self.details = details


class LLMGateway:
    def __init__(self, providers: dict[str, ChatProvider]):
        self.providers = providers

    def validate_provider_order(self, provider_order: Iterable[str]) -> list[str]:
        ordered = list(provider_order)
        unknown = [provider for provider in ordered if provider not in self.providers]
        if unknown:
            names = ", ".join(sorted(set(unknown)))
            raise ValueError(f"Unknown provider(s): {names}")
        return ordered

    async def complete(self, message: str, provider_order: list[str]) -> ChatResult:
        attempted: list[str] = []
        failures: list[ProviderFailure] = []

        for provider_name in provider_order:
            provider = self.providers[provider_name]
            attempted.append(provider_name)
            try:
                response = await provider.complete(message)
                return ChatResult(
                    provider_used=provider_name,
                    response=response,
                    attempted_providers=attempted,
                )
            except ProviderError as exc:
                failures.append(ProviderFailure(provider=provider_name, error=str(exc)))

        raise AllProvidersFailed(attempted_providers=attempted, details=failures)

    async def stream(self, message: str, provider_order: list[str]) -> StreamResult:
        attempted: list[str] = []
        failures: list[ProviderFailure] = []

        for provider_name in provider_order:
            provider = self.providers[provider_name]
            attempted.append(provider_name)
            chunk_iterator = provider.stream(message).__aiter__()
            try:
                first_chunk = await anext(chunk_iterator)
                return StreamResult(
                    provider_used=provider_name,
                    attempted_providers=attempted,
                    chunks=self._with_first_chunk(first_chunk, chunk_iterator),
                )
            except StopAsyncIteration:
                return StreamResult(
                    provider_used=provider_name,
                    attempted_providers=attempted,
                    chunks=self._empty_stream(),
                )
            except ProviderError as exc:
                failures.append(ProviderFailure(provider=provider_name, error=str(exc)))

        raise AllProvidersFailed(attempted_providers=attempted, details=failures)

    async def _with_first_chunk(
        self, first_chunk: str, rest: AsyncIterator[str]
    ) -> AsyncIterator[str]:
        yield first_chunk
        async for chunk in rest:
            yield chunk

    async def _empty_stream(self) -> AsyncIterator[str]:
        if False:
            yield ""
