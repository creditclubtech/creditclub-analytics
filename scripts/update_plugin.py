"""Refresh the installed reporting service plugin from the public Credit.Club catalog."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from live_runtime import publish
from plugin_version import PLUGIN
from update_runtime import UpdateRunner, codex_executable

MARKETPLACE = "creditclub"
RELEASE_CONFIG = Path(__file__).with_name("distribution.json")
CATALOG_URL = (
    json.loads(RELEASE_CONFIG.read_text(encoding="utf-8"))["repository"]
    if RELEASE_CONFIG.is_file()
    else None
)
PLUGIN_URL = CATALOG_URL
PLUGIN_ID = f"{PLUGIN}@{MARKETPLACE}"
LABEL = "club.credit.creditclub-analytics-updater"
MANIFEST = ".agents/plugins/marketplace.json"
RELEASE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
GIT_ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}


def command(*args, env=None):
    # The in-memory retry can run after Codex deleted the adapter's cwd.
    directory = state_directory()
    return subprocess.run(
        args,
        cwd=directory if directory.is_dir() else None,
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


def cache_directory():
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    return home / "plugins" / "cache" / MARKETPLACE / PLUGIN


def publish_runtime(path, version, sha):
    # Older builds and foreign directories must never authorize a code switch.
    if release_number(version) < (2, 2, 2):
        return
    expected = cache_directory().resolve() / version
    if path.resolve() != expected or not (expected / ".git").is_dir():
        raise ValueError("Unexpected Analytics installation path")
    checksums = git("-C", path, "show", f"{sha}:SHA256SUMS.json")
    publish(state_directory(), expected, version, CATALOG_URL, checksums)


def update(codex):
    installed = installed_plugin(codex)
    if installed is None or not installed["enabled"]:
        return
    if not CATALOG_URL:
        return
    marketplace = installed.get("marketplaceSource", {})
    source = marketplace.get("source", "").rstrip("/").removesuffix(".git")
    catalog = CATALOG_URL.rstrip("/").removesuffix(".git")
    if marketplace.get("sourceType") == "local":
        return  # ZIP installs stay on their original source.
    if marketplace.get("sourceType") != "git" or source != catalog:
        raise ValueError("Для обновления нужен публичный Git-каталог Credit.Club.")

    with tempfile.TemporaryDirectory(prefix=f"{PLUGIN}-update-") as directory:
        snapshot = Path(directory) / "catalog"
        sha = approved_release(snapshot)
        version = published_version(Path(directory) / "plugin", sha)
        if release_number(version) <= release_number(installed["version"]):
            # Recover a missing receipt after an interrupted installation or
            # an installation made by an older updater in the same profile.
            if version == installed["version"] and release_number(version) >= (2, 2, 2):
                path = cache_directory() / version
                if (
                    (path / ".git").is_dir()
                    and git("-C", path, "rev-parse", "HEAD").strip() == sha
                    and installed_plugin(codex) == installed
                ):
                    publish_runtime(path, version, sha)
            return
        # A check may outlive its chat. Respect user changes made during fetch.
        if installed_plugin(codex) != installed:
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
        installed_path = Path(result["installedPath"])
        if (
            not (installed_path / ".git").exists()
            or git("-C", installed_path, "rev-parse", "HEAD").strip() != sha
        ):
            raise ValueError("Установленный коммит отличается от записи в каталоге.")
        if release_number(version) >= (2, 2, 2):
            final = installed_plugin(codex)
            if (
                not final
                or not final["enabled"]
                or final["version"] != version
                or final["marketplaceSource"] != marketplace
            ):
                return
            publish_runtime(installed_path, version, sha)
    return version


def state_directory():
    # Share the legacy lock with 2.1.2 in the default profile. Isolate other profiles.
    default = Path.home() / ".codex"
    profile = Path(os.environ.get("CODEX_HOME") or default)
    if profile.resolve() != default.resolve():
        return profile / "plugin-data" / PLUGIN / "updates"
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
        return base / "Credit.Club" / "AnalyticsUpdater"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Credit.Club/AnalyticsUpdater"
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return base / LABEL


def check_for_update(codex):
    UpdateRunner(state_directory(), __file__, update, codex).check()


def start_background_updates(root, codex, stop):
    installed_copies = cache_directory()
    if not CATALOG_URL or root.resolve().parent != installed_copies.resolve():
        return
    runner = UpdateRunner(state_directory(), __file__, update, codex)
    return lambda: runner.start(stop)


if __name__ == "__main__":
    check_for_update(codex_executable)
