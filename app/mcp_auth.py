import hmac
import json


class BearerTokenASGI:
    """Protect an ASGI application with the existing Rybka bearer token."""

    def __init__(self, app, token: str):
        self.app = app
        self.token = token

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if len(self.token) < 32:
            await self._reject(send, 503, "RYBKA_API_TOKEN must contain at least 32 characters")
            return

        headers = dict(scope.get("headers", []))
        raw = headers.get(b"authorization", b"").decode("latin-1").strip()
        scheme, separator, supplied = raw.partition(" ")
        if not separator or scheme.lower() != "bearer" or not hmac.compare_digest(
            supplied.strip().encode("utf-8"), self.token.encode("utf-8")
        ):
            await self._reject(send, 401, "Unauthorized")
            return

        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(send, status: int, detail: str):
        body = json.dumps({"detail": detail}).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"cache-control", b"no-store"),
            ],
        })
        await send({"type": "http.response.body", "body": body})
