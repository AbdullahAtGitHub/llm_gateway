from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.gateway import AllProvidersFailed, LLMGateway
from app.providers import default_provider_registry


class ChatRequest(BaseModel):
    message: str
    provider_order: list[str] = Field(..., min_length=1)
    stream: bool = False

    @field_validator("message")
    @classmethod
    def message_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must not be empty")
        return value

    @field_validator("provider_order")
    @classmethod
    def provider_names_must_not_be_empty(cls, value: list[str]) -> list[str]:
        empty_positions = [index for index, provider in enumerate(value) if not provider.strip()]
        if empty_positions:
            raise ValueError("provider_order entries must not be empty")
        return value


app = FastAPI(title="LLM Gateway", version="0.1.0")
gateway = LLMGateway(default_provider_registry())


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={
            "error": "Invalid request",
            "details": _clean_validation_errors(exc.errors()),
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict):
        body = exc.detail
    else:
        body = {"error": exc.detail}
    return JSONResponse(status_code=exc.status_code, content=body)


@app.post("/chat", response_model=None)
async def chat(chat_request: ChatRequest) -> JSONResponse | StreamingResponse:
    try:
        provider_order = gateway.validate_provider_order(chat_request.provider_order)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"error": str(exc)}) from exc

    try:
        if chat_request.stream:
            stream_result = await gateway.stream(chat_request.message, provider_order)
            return StreamingResponse(
                _sse_events(stream_result.provider_used, stream_result.attempted_providers, stream_result.chunks),
                media_type="text/event-stream",
            )

        result = await gateway.complete(chat_request.message, provider_order)
        return JSONResponse(
            {
                "provider_used": result.provider_used,
                "response": result.response,
                "attempted_providers": result.attempted_providers,
            }
        )
    except AllProvidersFailed as exc:
        raise HTTPException(status_code=502, detail=_provider_failure_body(exc)) from exc


async def _sse_events(
    provider_used: str, attempted_providers: list[str], chunks: Any
):
    yield _sse_event(
        "metadata",
        {"provider_used": provider_used, "attempted_providers": attempted_providers},
    )
    async for chunk in chunks:
        yield _sse_event("chunk", {"delta": chunk})
    yield _sse_event("done", {"provider_used": provider_used})


def _sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _provider_failure_body(exc: AllProvidersFailed) -> dict[str, Any]:
    return {
        "error": "All providers failed",
        "attempted_providers": exc.attempted_providers,
        "details": [
            {"provider": failure.provider, "error": failure.error}
            for failure in exc.details
        ],
    }


def _clean_validation_errors(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned = []
    for error in errors:
        cleaned.append(
            {
                "field": ".".join(str(part) for part in error.get("loc", []) if part != "body"),
                "message": error.get("msg", "invalid value"),
            }
        )
    return cleaned
