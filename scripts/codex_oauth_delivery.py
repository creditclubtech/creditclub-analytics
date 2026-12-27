"""Start native Codex OAuth and deliver its callback over a private stdin pipe."""

import base64
import hashlib
import json
import os
import queue
import re
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from uuid import UUID

from gateway_mcp import (
    GATEWAY,
    GATEWAY_TOOL_NAMES,
    GATEWAY_TOOLS,
    VERSION,
    GatewayConnection,
    error_result,
    login_needed,
)
from report_session import SessionState
from update_runtime import CHECK_ERRORS, codex_executable
from welcome_delivery import deliver

SCOPES = ("reports:read", "reports:write", "reports:feedback", "users:admin")
TOKEN = re.compile(r"[A-Za-z0-9_-]{16,128}")
POLL_SECONDS = 1


class RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Login:
    def __init__(self, resource, server_name=GATEWAY):
        parsed = urlsplit(resource)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or not parsed.path.endswith("/reporting/mcp")
        ):
            raise ValueError("Некорректный HTTPS-адрес отчётности.")
        self.resource = resource
        self.server_name = server_name
        self.base = resource.removesuffix("/reporting/mcp")
        self.delivery = self.base + "/reporting/oauth/codex-delivery"
        endpoint_hash = hashlib.sha256(resource.encode()).digest()[:9]
        identifier = base64.urlsafe_b64encode(endpoint_hash).decode()
        self.session = SessionState(server_name, identifier)
        self.callback = self.base + "/reporting/oauth/codex-return/" + identifier
        ca_file = os.environ.get("CODEX_CA_CERTIFICATE")
        ca = ssl.create_default_context(cafile=ca_file)
        if not ca_file and sys.platform == "darwin":
            system_ca = Path("/etc/ssl/cert.pem")
            if system_ca.is_file():
                ca.load_verify_locations(cafile=str(system_ca))
        self.opener = build_opener(RejectRedirects(), HTTPSHandler(context=ca))
        self.status = {"status": "not_started"}
        self.revision = None
        self.pending_welcome = None
        self.login_question = None
        self.ready = threading.Event()
        self.ready.set()
        self.process = None
        self.stop = threading.Event()

    def request(self, url, *, payload=None, key=None):
        headers = {"Accept": "application/json"}
        if key is not None:
            headers["Authorization"] = "Bearer " + key
        if payload is not None:
            headers["Content-Type"] = "application/json"
        request = Request(
            url,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers=headers,
        )
        with self.opener.open(request, timeout=5) as response:
            return response.status, json.loads(response.read(8192))

    def browser_link(self, authorization_url):
        # Resolve only the gateway redirect. Opening the login screen in the
        # user's browser binds its cookie and starts Google sign-in.
        try:
            with self.opener.open(Request(authorization_url), timeout=10):
                pass
        except HTTPError as response:
            location = response.headers.get("Location", "")
            status = response.code
            response.close()
            if status in {302, 303}:
                parsed = urlsplit(location)
                fields = parse_qs(parsed.query)
                if (
                    parsed._replace(query="").geturl()
                    == self.base + "/reporting/oauth/login"
                    and set(fields) == {"request_id"}
                    and len(fields["request_id"]) == 1
                ):
                    return location
        raise RuntimeError(
            "Не удалось получить ссылку для входа. Повторите подключение в Codex."
        )

    def authorization(self, client_id, scopes):
        override = "{{url={},oauth={{client_id={},callback_url={}}}}}".format(
            *(json.dumps(value) for value in (self.resource, client_id, self.callback))
        )
        self.process = subprocess.Popen(
            [
                codex_executable(),
                "-c",
                f"mcp_servers.{self.server_name}={override}",
                "mcp",
                "login",
                self.server_name,
                "--no-browser",
                "--scopes",
                ",".join(scopes),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        lines = queue.Queue()

        def read_authorization(process):
            for line in process.stdout:
                value = line.strip()
                if value.startswith("https://"):
                    lines.put(value)
            lines.put(None)

        threading.Thread(
            target=read_authorization, args=(self.process,), daemon=True
        ).start()
        url = lines.get(timeout=15)
        if url is None:
            raise RuntimeError("Codex не начал OAuth-вход.")
        return url

    def start(self, scopes, *, restart=False, question_id=None):
        if question_id is not None:
            question_id = str(UUID(str(question_id)))
        if type(restart) is not bool:
            raise ValueError("Параметр restart должен быть логическим.")
        attempt_revision, was_signed_out = self.session.snapshot()
        if self.status["status"] == "awaiting_browser":
            if self.revision == attempt_revision and not restart:
                return self.status
            self.cancel()
            if not self.ready.wait(timeout=15):
                raise RuntimeError("Предыдущая попытка входа ещё завершается.")
        if (
            not isinstance(scopes, list)
            or not scopes
            or any(
                not isinstance(scope, str) or scope not in SCOPES for scope in scopes
            )
        ):
            raise ValueError("Укажи поддерживаемые права отчётности.")
        expires_at = time.monotonic()
        _, prepared = self.request(self.delivery, payload={})
        client_id = str(UUID(prepared["client_id"]))
        key = prepared["key"]
        ttl = prepared["expires_in"]
        if (
            prepared["redirect_uri"] != self.callback
            or not TOKEN.fullmatch(key)
            or type(ttl) is not int
            or not 1 <= ttl <= 600
        ):
            raise RuntimeError("Шлюз вернул некорректные параметры входа.")
        try:
            url = self.authorization(client_id, scopes)
            parsed = urlsplit(url)
            parameters = parse_qs(parsed.query, max_num_fields=20)
            if (
                parsed._replace(query="").geturl() != self.base + "/authorize"
                or parameters.get("client_id") != [client_id]
                or parameters.get("redirect_uri") != [self.callback]
                or parameters.get("code_challenge_method") != ["S256"]
            ):
                raise RuntimeError("Codex выбрал другой OAuth-адрес.")
            (state,) = parameters["state"]
            (challenge,) = parameters["code_challenge"]
            poll_url = self.delivery + "/" + client_id
            self.request(
                poll_url + "/bind",
                payload={"state": state, "code_challenge": challenge},
                key=key,
            )
            url = self.browser_link(url)
        except Exception:
            self.cancel()
            raise

        self.login_question = question_id
        self.pending_welcome = (
            "returning"
            if was_signed_out
            else ("greeting" if attempt_revision == 0 else None)
        )
        self.revision = attempt_revision
        self.status = {"status": "awaiting_browser", "authorization_url": url}
        if isinstance(prepared.get("login_message"), str):
            self.status["login_message"] = prepared["login_message"]
        self.ready.clear()
        threading.Thread(
            target=self.poll,
            args=(self.process, poll_url, key, state, expires_at + ttl),
            daemon=True,
        ).start()
        return self.status

    def poll(self, process, poll_url, key, state, expires_at):
        delay = POLL_SECONDS
        try:
            while (
                not self.stop.wait(delay)
                and time.monotonic() < expires_at
                and process.poll() is None
            ):
                try:
                    status, result = self.request(poll_url, key=key)
                except HTTPError as error:
                    if error.code != 429 and error.code < 500:
                        break
                    delay = min(delay * 2, 8)
                    continue
                except (URLError, TimeoutError):
                    delay = min(delay * 2, 8)
                    continue
                delay = POLL_SECONDS
                if status == 202:
                    continue
                if status != 200 or not isinstance(result, dict):
                    break
                approved = "code" in result
                expected = {"state", "code"} if approved else {"state", "error"}
                if (
                    set(result) != expected
                    or result["state"] != state
                    or (approved and not TOKEN.fullmatch(result["code"]))
                    or (not approved and result["error"] != "access_denied")
                ):
                    break
                callback = self.callback + "?" + urlencode(result) + "\n"
                if approved:
                    with self.session.change(
                        signed_out=False, expected_revision=self.revision
                    ) as revision:
                        process.stdin.write(callback)
                        process.stdin.close()
                        if process.wait(timeout=20) != 0:
                            raise RuntimeError("Login failed")
                    self.revision = revision
                    self.status = {"status": "authenticated"}
                else:
                    process.stdin.write(callback)
                    process.stdin.close()
                    process.wait(timeout=20)
                    self.status = {"status": "declined"}
                return
        except (
            OSError,
            ValueError,
            TypeError,
            RuntimeError,
            sqlite3.Error,
            subprocess.TimeoutExpired,
        ):
            pass
        finally:
            self.end_process(process)
            if self.status["status"] == "awaiting_browser":
                self.status = {"status": "failed"}
            self.ready.set()

    @staticmethod
    def end_process(process):
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def cancel(self):
        self.end_process(self.process)

    def screen_directory(self):
        return self.session.path.parent / "screens" / self.callback.rsplit("/", 1)[-1]

    def logout(self):
        if self.status["status"] == "awaiting_browser":
            self.cancel()
            if not self.ready.wait(timeout=8):
                raise RuntimeError("Вход ещё завершается.")
        override = "{url=" + json.dumps(self.resource) + "}"
        with self.session.change(signed_out=True) as revision:
            subprocess.run(
                [
                    codex_executable(),
                    "-c",
                    f"mcp_servers.{self.server_name}={override}",
                    "mcp",
                    "logout",
                    self.server_name,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=12,
                check=True,
            )
            self.pending_welcome = None
            # Only remove files generated for this endpoint by this adapter.
            try:
                for page in self.screen_directory().glob("*.html"):
                    if re.fullmatch(r"[a-f0-9]{32}\.html", page.name):
                        page.unlink(missing_ok=True)
            except OSError:
                pass
        self.revision = revision
        self.status = {"status": "signed_out"}
        return self.status

    def local_status(self, gateway):
        revision, signed_out = self.session.snapshot()
        if (
            not signed_out
            and self.ready.is_set()
            and gateway.revision == revision
            and gateway.failure_code == "authentication_required"
            and self.status["status"] in {"not_started", "authenticated"}
        ):
            return {"status": "sign_in_required"}
        if self.revision == revision:
            return self.status
        return {"status": "signed_out" if signed_out else "not_started"}


TOOLS = [
    {
        "name": "reports_login_start",
        "description": "Begin reporting service sign-in. Open the returned HTTPS link.",
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "question_id": {
                    "type": "string",
                    "format": "uuid",
                    "description": "Идентификатор исходного вопроса в этом чате.",
                },
                "restart": {
                    "type": "boolean",
                    "description": "Request a new link when the user explicitly asks to restart sign-in.",
                },
                "scopes": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": list(SCOPES),
                    },
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "reports_login_status",
        "description": "Check whether the current reporting service sign-in completed.",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "openWorldHint": False,
        },
        "inputSchema": {"type": "object", "additionalProperties": False},
    },
    {
        "name": "reports_logout",
        "description": (
            "Sign out of this reporting service only when the editor asks. "
            "Confirm the result without calling remote tools or starting a new sign-in."
        ),
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "openWorldHint": False,
        },
        "inputSchema": {"type": "object", "additionalProperties": False},
    },
]


def result_for(login, gateway, request, *, available_tools, default_scopes):
    method = request["method"]
    if method == "initialize":
        return {
            "protocolVersion": request["params"]["protocolVersion"],
            "capabilities": {"tools": {"listChanged": True}},
            "serverInfo": {
                "name": login.server_name,
                "title": "Credit.Club Analytics",
                "version": VERSION,
            },
            "instructions": (
                "Навык для анализа бизнес- и финансовых данных Credit.Club. "
                "Помогает сравнивать исторические результаты, отслеживать "
                "текущие показатели бизнеса и видеть прогноз."
            ),
        }
    if method == "tools/list":
        return {"tools": [*TOOLS, *available_tools]}
    if method == "ping":
        return {}
    if method == "tools/call":
        params = request["params"]
        if params["name"] == "reports_login_status":
            result = {**login.local_status(gateway), "plugin_version": VERSION}
        elif params["name"] == "reports_logout":
            try:
                gateway.close()
                result = login.logout()
            except (OSError, RuntimeError, sqlite3.Error, subprocess.SubprocessError):
                login.status = {"status": "sign_out_failed"}
                return error_result("reporting_sign_out_failed")
        elif params["name"] in GATEWAY_TOOL_NAMES:
            if login.status["status"] == "sign_out_failed":
                return error_result("reporting_sign_out_failed")
            revision, signed_out = login.session.snapshot()
            if not login.ready.is_set() and login.revision == revision:
                return login_needed(params["name"], "awaiting_browser")
            if signed_out:
                gateway.close()
                return login_needed(params["name"], "signed_out")
            arguments = params.get("arguments") or {}
            response = gateway.call(params["name"], arguments, revision)
            return deliver(
                login, gateway, params["name"], arguments, revision, response
            )
        elif params["name"] == "reports_login_start":
            try:
                result = login.start(
                    params.get("arguments", {}).get("scopes", default_scopes),
                    restart=params.get("arguments", {}).get("restart", False),
                    question_id=params.get("arguments", {}).get("question_id"),
                )
            except (
                OSError,
                RuntimeError,
                ValueError,
                KeyError,
                TypeError,
                queue.Empty,
            ):
                return {
                    "isError": True,
                    "content": [
                        {
                            "type": "text",
                            "text": "Не удалось начать вход через шлюз отчётности.",
                        }
                    ],
                }
        else:
            return None
        return {
            "content": [{"type": "text", "text": json.dumps(result)}],
            "structuredContent": result,
        }
    return None


class Adapter:
    # Bump this if an older stdio loop cannot use this adapter contract.
    runtime_api = 1

    def __init__(self, resource, server_name):
        self.root = Path(__file__).resolve().parents[1]
        self.version = VERSION
        self.login = Login(resource, server_name)
        self.gateway = GatewayConnection(codex_executable, resource, server_name)
        self.tools = [*TOOLS, *GATEWAY_TOOLS]
        self.after_call = None
        self.updates = None
        if server_name == "creditclub-analytics":
            try:
                from live_runtime import LiveRuntime
                from update_plugin import (
                    CATALOG_URL,
                    start_background_updates,
                    state_directory,
                )

                self.after_call = start_background_updates(
                    self.root, codex_executable, self.login.stop
                )
                if self.after_call and (self.root / ".git").is_dir():
                    self.updates = LiveRuntime(state_directory(), CATALOG_URL)
            except (ImportError, *CHECK_ERRORS):
                # A damaged updater must not interrupt login or reporting.
                pass

    def inherit(self, previous):
        if (
            not self.after_call
            or not self.updates
            or self.login.session.key != previous.login.session.key
        ):
            raise ValueError("Incompatible Analytics session")
        # Credentials stay with Codex. Carry only the state of this conversation,
        # including a pending greeting and any failed logout.
        for key in ("status", "revision", "pending_welcome", "login_question"):
            setattr(self.login, key, getattr(previous.login, key))
        for key in ("revision", "failure_code", "retry_after"):
            setattr(self.gateway, key, getattr(previous.gateway, key))

    def handle(self, request):
        try:
            return result_for(
                self.login,
                self.gateway,
                request,
                available_tools=GATEWAY_TOOLS,
                default_scopes=list(SCOPES),
            )
        except (sqlite3.Error, OSError):
            return error_result("reporting_session_state_unavailable")

    def close(self):
        self.login.stop.set()
        self.login.cancel()
        self.gateway.close()


def main():
    resource, *names = sys.argv[1:]
    server_name = names[0] if names else GATEWAY
    if len(names) > 1 or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", server_name):
        raise ValueError("Некорректное имя подключения отчётности.")
    active = Adapter(resource, server_name)
    try:
        for line in sys.stdin:
            request = json.loads(line)
            if "id" not in request:
                continue
            call = request["method"] == "tools/call"
            if call and active.updates is not None:
                previous_tools = active.tools
                active = active.updates.before_call(active)
                if previous_tools != active.tools:
                    print(
                        json.dumps(
                            {
                                "jsonrpc": "2.0",
                                "method": "notifications/tools/list_changed",
                            }
                        ),
                        flush=True,
                    )
            reply = {"jsonrpc": "2.0", "id": request["id"]}
            result = active.handle(request)
            if result is None:
                reply["error"] = {"code": -32601, "message": "Method not found"}
            else:
                reply["result"] = result
            print(json.dumps(reply), flush=True)
            if active.after_call is not None and call and result is not None:
                active.after_call()
    finally:
        active.close()


if __name__ == "__main__":
    main()
