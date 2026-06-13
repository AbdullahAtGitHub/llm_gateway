# LLM Gateway

A small FastAPI HTTP service that exposes one chat endpoint over multiple mocked LLM providers.

## Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
fastapi run app/main.py
```

The service runs at `http://127.0.0.1:8000`.

Interactive API docs are available at `http://127.0.0.1:8000/docs`.

## Endpoint

`POST /chat`

Request body:

```json
{
  "message": "hello",
  "provider_order": ["alpha", "beta"],
  "stream": false
}
```

Mock provider behavior:

- `alpha` succeeds unless the message contains `failalpha`.
- `beta` succeeds unless the message contains `failbeta`.
- Providers are attempted in the exact order supplied by `provider_order`.

### Non-streaming success

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "content-type: application/json" \
  -d '{"message":"hello","provider_order":["alpha","beta"],"stream":false}'
```

Example response:

```json
{
  "provider_used": "alpha",
  "response": "Hello from alpha: hello",
  "attempted_providers": ["alpha"]
}
```

### Fallback

`alpha` fails when the message contains `failalpha`. `beta` fails when the message contains `failbeta`.

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "content-type: application/json" \
  -d '{"message":"please failalpha only","provider_order":["alpha","beta"],"stream":false}'
```

Example response:

```json
{
  "provider_used": "beta",
  "response": "Hello from beta: please failalpha only",
  "attempted_providers": ["alpha", "beta"]
}
```

### All providers failed

This returns HTTP `502`.

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "content-type: application/json" \
  -d '{"message":"failalpha and failbeta","provider_order":["alpha","beta"],"stream":false}'
```

Example response:

```json
{
  "error": "All providers failed",
  "attempted_providers": ["alpha", "beta"],
  "details": [
    {"provider": "alpha", "error": "simulated failure"},
    {"provider": "beta", "error": "simulated failure"}
  ]
}
```

### Streaming

Streaming uses Server-Sent Events. The first event is metadata containing the provider used and attempted providers.

```bash
curl -N -X POST http://127.0.0.1:8000/chat \
  -H "content-type: application/json" \
  -d '{"message":"stream please","provider_order":["alpha","beta"],"stream":true}'
```

Example stream:

```text
event: metadata
data: {"provider_used": "alpha", "attempted_providers": ["alpha"]}

event: chunk
data: {"delta": "Hello "}

event: chunk
data: {"delta": "from alpha"}

event: chunk
data: {"delta": ": stream please"}

event: done
data: {"provider_used": "alpha"}
```

### Validation errors

Invalid requests return HTTP `400`.

Empty message:

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "content-type: application/json" \
  -d '{"message":"","provider_order":["alpha"],"stream":false}'
```

Unknown provider:

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "content-type: application/json" \
  -d '{"message":"hello","provider_order":["gamma"],"stream":false}'
```

## Test

```bash
pytest -v
```

## Design Notes

- Providers are hidden behind a small `ChatProvider` protocol so real SDK adapters can replace the mocks later.
- Fallback logic lives in `LLMGateway`, keeping the HTTP layer focused on validation and response formatting.
- Streaming selection reads the first chunk before sending the HTTP response. That allows fallback failures to happen before response headers are committed.
- Unknown providers, empty messages, and malformed requests return `400` with clear error bodies.
- If every provider fails, the API returns `502` with attempted providers and per-provider failure details.
