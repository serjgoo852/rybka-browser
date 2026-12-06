import inspect
from typing import Any, Awaitable, Callable


PROTOCOL_VERSIONS = {
    "2025-03-26",
    "2025-06-18",
    "2025-11-25",
    "2026-07-28",
}
LATEST_PROTOCOL_VERSION = "2026-07-28"

TOOLS = [
    {
        "name": "rybka_browser_status",
        "description": "Return whether Chromium is running and the URL of its current page.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "rybka_start_browser",
        "description": "Start or reconnect to the persistent remote Chromium browser.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "rybka_open_url",
        "description": "Open an HTTP or HTTPS URL in the remote Chromium browser.",
        "inputSchema": {
            "type": "object",
            "properties": {"url": {"type": "string", "format": "uri"}},
            "required": ["url"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rybka_read_page",
        "description": "Read the current page URL, title, and visible body text.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "rybka_click",
        "description": "Click a point on the current browser page using screenshot coordinates.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "x": {"type": "integer", "minimum": 0, "maximum": 5000},
                "y": {"type": "integer", "minimum": 0, "maximum": 5000},
            },
            "required": ["x", "y"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rybka_type_text",
        "description": "Type text into the currently focused browser element. Never use for passwords or secrets.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string", "maxLength": 10000}},
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rybka_press_key",
        "description": "Press a supported keyboard key such as Enter, Tab, Escape, or Backspace.",
        "inputSchema": {
            "type": "object",
            "properties": {"key": {"type": "string", "enum": [
                "Enter", "Tab", "Escape", "Backspace", "Delete", "ArrowUp", "ArrowDown",
                "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown", "Space"
            ]}},
            "required": ["key"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rybka_screenshot",
        "description": "Return a fresh screenshot of the current remote browser page.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


class MCPProtocol:
    """Small stateless Streamable HTTP JSON-RPC surface for Rybka's browser tools."""

    def __init__(self, name: str, version: str):
        self.name = name
        self.version = version

    async def handle(
        self,
        message: dict[str, Any],
        dispatch: Callable[[str, dict[str, Any]], Awaitable[Any]],
    ) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return self._error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid Request")

        request_id = message.get("id")
        method = message.get("method")
        if not isinstance(method, str):
            return self._error(request_id, -32600, "Invalid Request")

        if method.startswith("notifications/") and request_id is None:
            return None

        if method == "initialize":
            params = message.get("params") or {}
            requested = params.get("protocolVersion")
            version = requested if requested in PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION
            return self._result(request_id, {
                "protocolVersion": version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": self.name, "version": self.version},
                "instructions": (
                    "Control the user's persistent remote Chromium browser. "
                    "Never request or expose passwords, API keys, cookies, or other secrets."
                ),
            })

        if method == "ping":
            return self._result(request_id, {})

        if method == "tools/list":
            return self._result(request_id, {"tools": TOOLS})

        if method == "tools/call":
            params = message.get("params") or {}
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if not isinstance(name, str) or not isinstance(arguments, dict):
                return self._error(request_id, -32602, "Invalid tool arguments")
            if name not in {tool["name"] for tool in TOOLS}:
                return self._error(request_id, -32602, "Unknown tool")
            try:
                result = dispatch(name, arguments)
                if inspect.isawaitable(result):
                    result = await result
                if isinstance(result, dict) and result.get("type") == "image":
                    content = [{
                        "type": "image",
                        "data": result["data"],
                        "mimeType": result.get("mimeType", "image/png"),
                    }]
                else:
                    content = [{"type": "text", "text": str(result)}]
                return self._result(request_id, {"content": content, "isError": False})
            except Exception as exc:
                return self._result(request_id, {
                    "content": [{"type": "text", "text": str(exc)[:1000]}],
                    "isError": True,
                })

        return self._error(request_id, -32601, "Method not found")

    @staticmethod
    def _result(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
