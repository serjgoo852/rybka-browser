import asyncio
import unittest

from app.mcp_auth import BearerTokenASGI


class BearerTokenASGITests(unittest.IsolatedAsyncioTestCase):
    async def _request(self, token, authorization):
        events = []

        async def app(scope, receive, send):
            events.append("called")
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        middleware = BearerTokenASGI(app, token)
        headers = []
        if authorization is not None:
            headers.append((b"authorization", authorization.encode("utf-8")))
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        await middleware(
            {"type": "http", "method": "POST", "path": "/mcp/", "headers": headers},
            receive,
            send,
        )
        return events, sent

    async def test_valid_bearer_token_reaches_mcp_app(self):
        token = "x" * 40
        events, sent = await self._request(token, f"Bearer {token}")
        self.assertEqual(events, ["called"])
        self.assertEqual(sent[0]["status"], 204)

    async def test_missing_or_wrong_token_is_rejected_without_calling_mcp(self):
        token = "x" * 40
        for supplied in (None, "Bearer " + "y" * 40, "Basic " + token):
            with self.subTest(supplied=supplied):
                events, sent = await self._request(token, supplied)
                self.assertEqual(events, [])
                self.assertEqual(sent[0]["status"], 401)

    async def test_short_server_token_fails_closed(self):
        events, sent = await self._request("too-short", "Bearer too-short")
        self.assertEqual(events, [])
        self.assertEqual(sent[0]["status"], 503)


if __name__ == "__main__":
    unittest.main()
