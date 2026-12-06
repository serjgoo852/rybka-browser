import unittest

from app.mcp_protocol import MCPProtocol


class MCPProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.protocol = MCPProtocol("Rybka Browser", "0.4.0")
        self.calls = []

        async def dispatch(name, arguments):
            self.calls.append((name, arguments))
            return "OK"

        self.dispatch = dispatch

    async def test_initialize_negotiates_protocol_and_advertises_tools(self):
        response = await self.protocol.handle({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
        }, self.dispatch)
        self.assertEqual(response["result"]["protocolVersion"], "2025-11-25")
        self.assertIn("tools", response["result"]["capabilities"])

    async def test_tools_list_exposes_browser_controls(self):
        response = await self.protocol.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, self.dispatch)
        names = {tool["name"] for tool in response["result"]["tools"]}
        self.assertIn("rybka_open_url", names)
        self.assertIn("rybka_screenshot", names)

    async def test_tool_call_dispatches_arguments_and_returns_text_content(self):
        response = await self.protocol.handle({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "rybka_open_url", "arguments": {"url": "https://github.com"}},
        }, self.dispatch)
        self.assertEqual(self.calls, [("rybka_open_url", {"url": "https://github.com"})])
        self.assertEqual(response["result"]["content"], [{"type": "text", "text": "OK"}])

    async def test_notifications_return_no_json_response(self):
        response = await self.protocol.handle({
            "jsonrpc": "2.0",
            "method": "notifications/initialized",
        }, self.dispatch)
        self.assertIsNone(response)

    async def test_unknown_method_returns_json_rpc_error(self):
        response = await self.protocol.handle({"jsonrpc": "2.0", "id": 4, "method": "unknown"}, self.dispatch)
        self.assertEqual(response["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
