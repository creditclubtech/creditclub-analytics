"""Refresh the installed reporting service plugin from the public CreditClub catalog."""

import errno
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

MARKETPLACE = "creditclub-reports"
RELEASE_CONFIG = Path(__file__).with_name("distribution.json")
CATALOG_URL = json.loads(RELEASE_CONFIG.read_text(encoding="utf-8"))["repository"]
LEGACY_CATALOG = (
    "https://gitlab.credit.club/creditclubteam/mini-apps/creditclub-investor-insights"
)
PLUGIN_URL = CATALOG_URL
PLUGIN = "creditclub-investor-insights"
PLUGIN_ID = f"{PLUGIN}@{MARKETPLACE}"
LABEL = "club.credit.creditclub-investor-insights-updater"
INTERVAL_SECONDS = 30 * 60
MANIFEST = ".agents/plugins/marketplace.json"
RELEASE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
GIT_ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}


def command(*args, env=None):
    return subprocess.run(
        args,
        env=env,
        check=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout


def git(*args):
    return command("git", *args, env=GIT_ENV)


def release_number(version):
    match = RELEASE.fullmatch(version)
    if not match:
        raise ValueError("Ожидалась стабильная версия плагина.")
    return tuple(map(int, match.groups()))


def installed_plugin(codex):
    data = json.loads(
        command(
            codex, "plugin", "list", "--marketplace", MARKETPLACE, "--json", env=GIT_ENV
        )
    )
    return next(
        (item for item in data["installed"] if item["pluginId"] == PLUGIN_ID), None
    )


def approved_release(snapshot):
    git(
        "clone",
        "--quiet",
        "--depth=1",
        "--single-branch",
        CATALOG_URL,
        snapshot,
    )
    manifest_path = snapshot / MANIFEST
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = [entry for entry in manifest["plugins"] if entry["name"] == PLUGIN]
    if manifest["name"] != MARKETPLACE or len(entries) != 1:
        raise ValueError("Запись отчётности отсутствует в каталоге.")
    sha = git("-C", snapshot, "rev-parse", "HEAD").strip()
    if entries[0]["source"] != {"source": "local", "path": "./"} or not re.fullmatch(
        r"[a-f0-9]{40}", sha
    ):
        raise ValueError("Unexpected marketplace entry.")
    entries[0]["source"] = {"source": "url", "url": PLUGIN_URL, "sha": sha}
    manifest["plugins"] = entries
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return sha


def published_version(checkout, sha):
    git("init", "--quiet", checkout)
    git("-C", checkout, "fetch", "--quiet", "--depth=1", "--no-tags", PLUGIN_URL, sha)
    manifest = json.loads(
        git("-C", checkout, "show", f"{sha}:.codex-plugin/plugin.json")
    )
    if manifest["name"] != PLUGIN:
        raise ValueError("Манифест выпущенного коммита содержит другой плагин.")
    return manifest["version"]


def update(codex):
    installed = installed_plugin(codex)
    if installed is None or not installed["enabled"]:
        return
    marketplace = installed.get("marketplaceSource", {})
    source = marketplace.get("source", "").rstrip("/").removesuffix(".git")
    if marketplace.get("sourceType") != "git" or source not in {
        CATALOG_URL.rstrip("/").removesuffix(".git"),
        LEGACY_CATALOG,
    }:
        raise ValueError("Для обновления нужен публичный Git-каталог Credit.Club.")

    with tempfile.TemporaryDirectory(prefix="investor-insights-update-") as directory:
        snapshot = Path(directory) / "catalog"
        sha = approved_release(snapshot)
        version = published_version(Path(directory) / "plugin", sha)
        if release_number(version) <= release_number(installed["version"]):
            return
        override = (
            f'marketplaces.{MARKETPLACE}={{source_type="local",'
            f"source={json.dumps(str(snapshot))}}}"
        )
        result = json.loads(
            command(
                codex, "-c", override, "plugin", "add", PLUGIN_ID, "--json", env=GIT_ENV
            )
        )
        if result["pluginId"] != PLUGIN_ID or result["version"] != version:
            raise ValueError("Codex вернул другую версию после обновления.")
    return version


def acquire_lock(lock):
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno != errno.EACCES:
                raise
            return False
    else:
        import fcntl

        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    return True


def state_directory():
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
        return base / "Credit.Club" / "InvestorInsightsUpdater"
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library/Application Support/Credit.Club/InvestorInsightsUpdater"
        )
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return base / LABEL


def check_for_update(codex):
    directory = state_directory()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    attempted_at = directory / "last-check"
    with (directory / "update.lock").open("a+b") as lock:
        lock.seek(0)
        if not acquire_lock(lock):
            return
        try:
            age = time.time() - attempted_at.stat().st_mtime
        except FileNotFoundError:
            age = INTERVAL_SECONDS
        if 0 <= age < INTERVAL_SECONDS:
            return
        attempted_at.touch()
        update(codex())


def start_background_updates(root, codex, stop):
    codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    installed_copies = codex_home / "plugins" / "cache" / MARKETPLACE / PLUGIN
    if root.resolve().parent != installed_copies.resolve():
        return

    def worker():
        while not stop.is_set():
            try:
                check_for_update(codex)
            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                RuntimeError,
                subprocess.SubprocessError,
            ):
                # A failed background check must not interrupt the MCP session.
                pass
            if stop.wait(INTERVAL_SECONDS):
                break

    threading.Thread(target=worker, name="reporting-plugin-update", daemon=True).start()
