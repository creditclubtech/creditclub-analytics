"""Keep the chat's MCP tools live while native Codex reconnects to the gateway."""

import json
import queue
import re
import subprocess
import tempfile
import threading
import time
from contextlib import suppress
from pathlib import Path

from plugin_version import PLUGIN, VERSION_HEADER, codex_headers

GATEWAY = "creditclub-analytics-gateway"
RECONNECT_DELAY = 15
VERSION = codex_headers().get(VERSION_HEADER, "1")

GATEWAY_TOOLS = json.loads(
    Path(__file__).with_name("report-tools.json").read_text(encoding="utf-8")
)
GATEWAY_TOOL_NAMES = {item["name"] for item in GATEWAY_TOOLS}


class NativeMcpError(RuntimeError):
    """A native app-server RPC could not complete."""


def error_result(code):
    return {
        "isError": True,
        "content": [{"type": "text", "text": json.dumps({"code": code})}],
    }


def login_needed(tool_name, status):
    payload = {
        "status": status,
        "code": (
            "authorization_pending"
            if status == "awaiting_browser"
            else "authentication_required"
        ),
    }
    return {
        "isError": tool_name != "reports_connection",
        "structuredContent": payload,
        "content": [{"type": "text", "text": json.dumps(payload)}],
    }


def tool_auth_error(result):
    if not result.get("isError"):
        return None
    challenges = (result.get("_meta") or {}).get("mcp/www_authenticate", [])
    if isinstance(challenges, str):
        challenges = [challenges]
    for challenge in challenges or []:
        if isinstance(challenge, str) and challenge.lower().startswith("bearer "):
            error = re.search(r'\berror\s*=\s*"?([\w-]+)', challenge, re.I)
            if error is None or error[1].lower() == "invalid_token":
                return "authentication_required"
            if error[1].lower() == "insufficient_scope":
                return "reporting_insufficient_scope"
    if any(
        item.get("text")
        == "MCP authentication required. Reconnect to continue using this server."
        for item in result.get("content", [])
    ):
        return "authentication_required"
    return None


class GatewayConnection:
    def __init__(self, executable, url, server_name=GATEWAY):
        self.executable = executable
        self.url = url
        self.server_name = server_name
        # The updater may replace the installation before the first tool call.
        # Keep the original value across native reconnects in this process.
        self.headers = codex_headers() if server_name in (PLUGIN, GATEWAY) else {}
        self.process = None
        self.workspace = None
        self.thread_id = None
        self.revision = -1
        self.request_id = 0
        self.replies = queue.Queue()
        self.failure_code = None
        self.retry_after = 0

    def start(self, revision):
        self.workspace = tempfile.TemporaryDirectory(prefix="creditclub-analytics-mcp-")
        cwd = self.workspace.name
        command = [self.executable()]
        for feature in ("plugins", "apps", "hooks"):
            command.extend(("--disable", feature))

        self.process = subprocess.Popen(
            [*command, "app-server", "--listen", "stdio://"],
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.replies = queue.Queue()
        threading.Thread(
            target=self.read_replies, args=(self.process, self.replies), daemon=True
        ).start()
        self.request(
            "initialize",
            {
                "clientInfo": {
                    "name": "creditclub-analytics-mcp",
                    "version": self.headers.get(VERSION_HEADER, VERSION),
                },
                "capabilities": {"experimentalApi": True},
            },
        )
        self.send({"method": "initialized", "params": {}})
        # Read configuration before starting an MCP client. Limit this
        # private connection to the reporting service while retaining Codex's
        # ordinary OAuth storage and any managed restrictions.
        config = self.request("config/read", {"cwd": cwd})["config"]
        servers = {
            name: {"enabled": False}
            for name in config.get("mcp_servers", {})
            if name != self.server_name
        }
        servers[self.server_name] = {"url": self.url, "tool_timeout_sec": 190}
        if self.headers:
            servers[self.server_name]["http_headers"] = self.headers
        result = self.request(
            "thread/start",
            {"cwd": cwd, "ephemeral": True, "config": {"mcp_servers": servers}},
        )
        self.thread_id = result["thread"]["id"]
        self.revision = revision

    @staticmethod
    def read_replies(process, replies):
        try:
            with process.stdout as stream:
                for line in stream:
                    message = json.loads(line)
                    if "id" in message and ("result" in message or "error" in message):
                        replies.put(message)
        finally:
            replies.put(None)

    def send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def request(self, method, params, *, timeout=15):
        self.request_id += 1
        identifier = self.request_id
        self.send({"id": identifier, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            reply = self.replies.get(timeout=max(0.01, deadline - time.monotonic()))
            if reply is None:
                break
            if reply["id"] != identifier:
                continue
            if "error" in reply:
                raise NativeMcpError(reply["error"]["message"])
            return reply["result"]
        raise NativeMcpError("MCP response unavailable")

    def call(self, name, arguments, revision):
        if self.revision == revision and time.monotonic() < self.retry_after:
            return self.failure_result(name)
        self.failure_code = None
        self.retry_after = 0
        try:
            if (
                self.process is None
                or self.process.poll() is not None
                or (self.revision != revision)
            ):
                self.close()
                self.start(revision)
            result = self.request(
                "mcpServer/tool/call",
                {
                    "server": self.server_name,
                    "threadId": self.thread_id,
                    "tool": name,
                    "arguments": arguments,
                },
                timeout=200,
            )
            # A native client may return the auth challenge as a tool result.
            auth_error = tool_auth_error(result)
            if auth_error == "reporting_insufficient_scope":
                return error_result(auth_error)
            if auth_error == "authentication_required":
                self.failure_code = "authentication_required"
            else:
                return {
                    key: result[key]
                    for key in ("content", "structuredContent", "isError", "_meta")
                    if key in result
                }
        except NativeMcpError as error:
            message = str(error).strip().lower()
            if "insufficient_scope" in message or "403 forbidden" in message:
                return error_result("reporting_access_denied")
            self.failure_code = (
                "authentication_required"
                if message == "token expired"
                or any(
                    s in message
                    for s in (
                        "auth required",
                        "401 unauthorized",
                        "invalid_grant",
                        "invalid_token",
                        "mcp startup failed: token expired",
                    )
                )
                else "reporting_connection_unavailable"
            )
        except (OSError, ValueError, queue.Empty, subprocess.SubprocessError):
            self.failure_code = "reporting_connection_unavailable"
        self.close()
        self.revision = revision
        self.retry_after = time.monotonic() + RECONNECT_DELAY
        return self.failure_result(name)

    def failure_result(self, name):
        if self.failure_code == "authentication_required":
            return login_needed(name, "sign_in_required")
        return error_result(self.failure_code)

    def close(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            with suppress(OSError):
                self.process.stdin.close()
            self.process = None
        if self.workspace is not None:
            self.workspace.cleanup()
            self.workspace = None
