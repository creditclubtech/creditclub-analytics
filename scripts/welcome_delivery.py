"""Attach a private navigation page without changing MCP receipts or credentials."""

import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

SCRIPTS = (
    Path(__file__).resolve().parents[1] / "skills" / "creditclub-analytics" / "scripts"
)
REFRESH = {
    "reports_create",
    "reports_edit",
    "reports_copy",
    "reports_restore",
    "reports_official_create",
    "reports_official_publish",
    "reports_set_visibility",
    "reports_set_access",
    "reports_delete",
}
UNAVAILABLE = "Инструкция временно недоступна. Попробуйте открыть её позже."
RETRY = "Не удалось обновить каталог. Повторите запрос в чате."
ERRORS = (
    sqlite3.Error,
    OSError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    ImportError,
    RuntimeError,
    IndexError,
)


def payload(response):
    if response.get("isError") or not isinstance(
        response.get("structuredContent"), dict
    ):
        raise ValueError("unavailable")
    return response["structuredContent"]


def attach(response, data):
    block = {
        "type": "text",
        "text": json.dumps({"presentation": data}, ensure_ascii=False),
    }
    return {**response, "content": [*response.get("content", []), block]}


def render(login, revision, page, section, greeting):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    from welcome import present

    # Each session and domain has its own file. Replace atomically, never
    # read an earlier snapshot as input. Keep the opaque key out of HTML.
    key = page["page_key"]
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("invalid view")
    file_id = hashlib.sha256(f"{revision}:{key}".encode()).hexdigest()[:32]
    with login.session.database() as db:
        db.execute("BEGIN IMMEDIATE")
        if login.session.read(db) != (revision, False):
            raise ValueError("session changed")
        directory = login.screen_directory()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        return present(page, directory / (file_id + ".html"), section, greeting)


def deliver(login, gateway, name, args, revision, response):
    if response.get("isError"):
        return response
    question = args.get("question") or {}
    greeting = None
    if name == "reports_connection":
        if (
            not login.pending_welcome
            or login.revision != revision
            or login.status["status"] != "authenticated"
            or args.get("open_workspace")
            or question.get("chat_id")
            or (
                login.login_question
                and login.login_question != question.get("question_id")
            )
            or ((response.get("structuredContent") or {}).get("result") or {}).get(
                "environment"
            )
            != "prod"
        ):
            return response
        greeting = login.pending_welcome
        login.pending_welcome = None
    elif name in REFRESH:
        receipt = response.get("structuredContent") or {}
        if (
            receipt.get("outcome") not in {"applied", "unchanged"}
            or not args.get("operation_id")
            or receipt.get("operation_id") != args["operation_id"]
        ):
            return response
    elif name != "reports_welcome":
        return response

    section = args.get("section", "reports")
    try:
        if name == "reports_welcome":
            page = payload(response)
        else:
            browse = {k: args[k] for k in ("domain", "question") if args.get(k)}
            if not greeting:
                verified = payload(gateway.call("reports_catalog", browse, revision))
                if verified.get("domain") not in {
                    "employees",
                    "shareholders",
                } or not all(
                    isinstance(verified.get(k), list)
                    for k in ("common", "mine", "shared_with_me")
                ):
                    raise ValueError("incomplete catalog")
                browse["domain"] = verified["domain"]
            page = payload(
                gateway.call(
                    "reports_welcome",
                    {**browse, "section": "start" if greeting else "reports"},
                    revision,
                )
            )
            if not greeting and not page.get("catalog"):
                raise ValueError("catalog unavailable")
        info = render(login, revision, page, section, greeting)
        if name in REFRESH:
            info["catalog_refreshed"] = True
        return attach(response, info)
    except ERRORS:
        # Never turn a confirmed write into an apparent failure.
        if name in REFRESH:
            return attach(response, {"catalog_refreshed": False, "message": RETRY})
        return attach(
            response,
            {
                "message": (
                    UNAVAILABLE
                    if section == "guide" or greeting
                    else "Справка временно недоступна. Попробуйте позже."
                )
            },
        )
