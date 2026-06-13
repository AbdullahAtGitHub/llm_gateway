from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol


class ProviderError(Exception):
    """Raised when a provider cannot produce a chat response."""


class ChatProvider(Protocol):
    name: str

    async def complete(self, message: str) -> str:
        """Return a complete response for a message."""

    async def stream(self, message: str) -> AsyncIterator[str]:
        """Yield a response in chunks."""


@dataclass(frozen=True)
class MockProvider:
    name: str
    failure_word: str

    async def complete(self, message: str) -> str:
        self._raise_if_configured_failure(message)
        await asyncio.sleep(0)
        return f"Hello from {self.name}: {message}"

    async def stream(self, message: str) -> AsyncIterator[str]:
        self._raise_if_configured_failure(message)
        chunks = [f"Hello ", f"from {self.name}", f": {message}"]
        for chunk in chunks:
            await asyncio.sleep(0)
            yield chunk

    def _raise_if_configured_failure(self, message: str) -> None:
        if self.failure_word in message.lower():
            raise ProviderError("simulated failure")


def default_provider_registry() -> dict[str, ChatProvider]:
    return {
        "alpha": MockProvider(name="alpha", failure_word="failalpha"),
        "beta": MockProvider(name="beta", failure_word="failbeta"),
    }
