"""Bounded Streamable HTTP transport shared by the hosted MCP profiles."""

import asyncio
import json
import logging
import time

from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse

MAX_REQUEST = 64 * 1024
MAX_RESPONSE = 128 * 1024
MAX_CONNECTIONS = 16
DEADLINE = 30


class PayloadLimit(Exception):
    pass


class MCPHTTPBoundary:
    def __init__(self, app):
        self.app = app
        self.connections = 0

    @staticmethod
    def answer(status: int, code: str, headers=None):
        return JSONResponse({"error": code}, status_code=status, headers=headers)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.monotonic()
        status = 0
        response_bytes = 0

        async def no_store(message):
            nonlocal status, response_bytes
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [(key, val) for key, val in message["headers"] if key != b"cache-control"]
                message = {
                    **message,
                    "headers": [*headers, (b"cache-control", b"private, no-store")],
                }
            elif message["type"] == "http.response.body":
                response_bytes += len(message.get("body", b""))
            await send(message)

        if self.connections >= MAX_CONNECTIONS:
            await self.answer(503, "pilot_busy")(scope, receive, no_store)
            return
        self.connections += 1
        try:
            request = Request(scope, receive)
            try:
                async with asyncio.timeout(DEADLINE) as deadline:
                    request.state.deadline = deadline
                    response = await self.dispatch(request)
            except TimeoutError:
                response = self.answer(504, "request_timeout")
            except ClientDisconnect:
                return
            await response(scope, receive, no_store)
        finally:
            self.connections -= 1
            if status:
                logging.getLogger(type(self).__module__).info(
                    "hosted_http status=%d response_bytes=%d latency_ms=%d",
                    status,
                    response_bytes,
                    int((time.monotonic() - started) * 1000),
                )

    @staticmethod
    def extend_deadline(request: Request, seconds: float) -> None:
        """Allow this request up to `seconds` from now instead of the default deadline."""
        request.state.deadline.reschedule(asyncio.get_running_loop().time() + seconds)

    async def run_connected(self, request: Request, body: bytes, limit: int):
        # The JSON transport does not consume disconnect messages while awaiting a reply.
        # Cancelling the request lets the SDK terminate its stateless transport and handler.
        async def disconnected():
            while (await request.receive())["type"] != "http.disconnect":
                pass

        sdk = asyncio.create_task(self.run_sdk(request, body, limit))
        peer = asyncio.create_task(disconnected())
        try:
            await asyncio.wait((sdk, peer), return_when=asyncio.FIRST_COMPLETED)
            if peer.done():
                peer.result()
                raise ClientDisconnect
            return sdk.result()
        finally:
            sdk.cancel()
            peer.cancel()
            await asyncio.gather(sdk, peer, return_exceptions=True)

    @staticmethod
    async def read_request(request: Request):
        if request.headers.get("content-encoding", "identity").lower() != "identity":
            raise ValueError("Unsupported content encoding")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_REQUEST:
                raise PayloadLimit
            body.extend(chunk)
        method = json.loads(body.decode("utf-8"))
        if not isinstance(method, dict):
            raise ValueError("Expected one JSON-RPC message")
        return bytes(body), method

    async def run_sdk(self, request: Request, body: bytes, limit: int):
        # This profile uses single JSON responses. Buffer up to the wire limit before
        # sending a response so oversize results cannot leak partial bodies.
        sent = False
        start = None
        response = bytearray()
        oversized = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body}
            # Only run_connected reads the real ASGI channel after the body.
            return await asyncio.Future()

        async def capture(message):
            nonlocal start, oversized
            if message["type"] == "http.response.start":
                start = message
            elif message["type"] == "http.response.body":
                chunk = message.get("body", b"")
                if len(response) + len(chunk) > limit:
                    oversized = True
                if not oversized:
                    response.extend(chunk)

        # Do not pass credentials or caller-supplied identity headers into MCP.
        headers = [item for item in request.scope["headers"] if item[0] != b"authorization"]
        await self.app({**request.scope, "headers": headers}, receive, capture)
        if oversized:
            return self.answer(413, "response_too_large")

        async def replay(scope, receive, send):
            if start is not None:
                await send(start)
                await send({"type": "http.response.body", "body": bytes(response)})

        return replay
