from ipaddress import ip_address
from urllib.parse import urlsplit

from fastapi import HTTPException
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

MAX_BODY = 32768


class HTTPGuards:
    def __init__(self, app, origins):
        self.app = app
        self.origins = frozenset(origins)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
            await send(message)

        headers = Headers(scope=scope)
        try:
            host = urlsplit("//" + headers.get("host", ""))
            peer = scope.get("client")
            local = (host.hostname in {"localhost", "127.0.0.1", "::1"} and not host.username
                     and not host.path and not host.query and not host.fragment
                     and peer is not None and ip_address(peer[0]).is_loopback)
        except ValueError:
            local = False
        origin = headers.get("origin")
        if not local or (origin is not None and origin not in self.origins) or (
            origin is None and headers.get("sec-fetch-site") == "cross-site"
        ):
            await JSONResponse({"detail": "Loopback requests only"}, status_code=403)(scope, receive, send_headers)
            return
        size = headers.get("content-length", "")
        if size.isdecimal() and (len(size) > 12 or int(size) > MAX_BODY):
            await JSONResponse({"detail": "Request body is too large"}, status_code=413)(scope, receive, send_headers)
            return

        consumed = 0

        async def read_bounded():
            nonlocal consumed
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > MAX_BODY:
                    raise HTTPException(413, "Request body is too large")
            return message

        await self.app(scope, read_bounded, send_headers)

