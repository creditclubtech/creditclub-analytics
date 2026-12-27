"""Activate verified Analytics releases between calls on one Codex stdio connection."""

import hashlib
import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from pathlib import Path

from plugin_version import PLUGIN, STABLE, VERSION_HEADER
from update_runtime import RETRY_SECONDS

RECEIPT = "active-release.json"
ENTRY = "codex_oauth_delivery"
CONFIG = ".codex-plugin/reporting-mcp.json"


def number(value):
    if not isinstance(value, str) or not STABLE.fullmatch(value):
        raise ValueError("Invalid stable version")
    return tuple(map(int, value.split(".")))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def publish(directory, root, version, repository, checksums):
    """Called under the update lock after Codex confirmed the exact Git commit."""
    number(version)
    index = (root / "SHA256SUMS.json").read_bytes()
    if json.loads(index) != json.loads(checksums):
        raise ValueError("Unexpected release checksums")
    receipt = json.dumps(
        {"version": version, "repository": repository, "index": digest(index)}
    )
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / RECEIPT
    if target.is_file() and target.read_bytes() == receipt.encode():
        return
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as file:
        pending = Path(file.name)
        file.write(receipt.encode())
    try:
        os.replace(pending, target)
    finally:
        pending.unlink(missing_ok=True)


def verify(root, receipt, repository, resource):
    # The receipt never supplies a command, URL to connect to, or import path.
    if (
        root.resolve() != root
        or not (root / ".git").is_dir()
        or (root / ".git").is_symlink()
    ):
        raise ValueError("Missing or redirected installation")
    index = (root / "SHA256SUMS.json").read_bytes()
    if receipt["repository"] != repository or digest(index) != receipt["index"]:
        raise ValueError("Unexpected installation source")
    files = json.loads(index)
    scripts = root / "scripts"
    skill = root / "skills" / PLUGIN / "scripts"
    required = {
        CONFIG,
        ".codex-plugin/plugin.json",
        "scripts/distribution.json",
        "scripts/report-tools.json",
        f"scripts/{ENTRY}.py",
    }
    for folder in (scripts, skill):
        for item in folder.iterdir():
            if item.name == "__pycache__":
                continue
            if not item.is_file() or item.is_symlink():
                raise ValueError("Unexpected module in Analytics release")
            required.add(item.relative_to(root).as_posix())
    if not required.issubset(files):
        raise ValueError("Incomplete Analytics release")
    for name, expected in files.items():
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError("Invalid release path")
        path = root / name
        if (
            not path.is_relative_to(root)
            or path.resolve() != path
            or digest(path.read_bytes()) != expected
        ):
            raise ValueError("Invalid Analytics file")
    manifest = read(root / ".codex-plugin/plugin.json")
    server = read(root / CONFIG)["mcpServers"][PLUGIN]
    if (
        manifest["name"] != PLUGIN
        or manifest["version"] != receipt["version"]
        or manifest["repository"] != repository
        or read(scripts / "distribution.json")["repository"] != repository
        or server["command"] != "python3"
        or server["args"] != [f"scripts/{ENTRY}.py", resource, PLUGIN]
        or server["cwd"] != "."
    ):
        raise ValueError("Incompatible Analytics adapter")


def script_paths(root):
    return (root / "scripts", root / "skills" / PLUGIN / "scripts")


def local_modules(root):
    folders = script_paths(root)
    return {
        name: module
        for name, module in sys.modules.copy().items()
        if (file := getattr(module, "__file__", None))
        and Path(file).parent in folders
        and name != "__main__"
    }


def load(current, root):
    # This interpreter belongs exclusively to this stdio adapter. Replace only
    # its own modules. Keep __main__ and the stream loop alive. No login thread
    # or tool call can be in flight here. Old references remain valid on error.
    previous = local_modules(current.root)
    old_path = sys.path.copy()
    old_dirs = {str(p) for p in script_paths(current.root)}
    sys.path[:] = [str(root / "scripts"), *(p for p in old_path if p not in old_dirs)]
    for name in previous:
        del sys.modules[name]
    try:
        importlib.invalidate_caches()
        module = importlib.import_module(ENTRY)
        if (
            Path(module.__file__) != root / "scripts" / (ENTRY + ".py")
            or module.VERSION != root.name
            or module.Adapter.runtime_api != 1
        ):
            raise ValueError("Incorrect runtime")
        candidate = module.Adapter(current.login.resource, PLUGIN)
        if (
            candidate.root != root
            or candidate.gateway.headers.get(VERSION_HEADER) != root.name
        ):
            raise ValueError("Inconsistent gateway version")
        candidate.inherit(current)
        # Codex can remove the directory in which this interpreter started.
        # Native OAuth commands must still have a valid working directory.
        os.chdir(root)
        return candidate
    except (Exception, SystemExit):
        for name in local_modules(root):
            del sys.modules[name]
        sys.modules.update(previous)
        sys.path[:] = old_path
        raise


class LiveRuntime:
    """One local stat per real tool call. No polling, timers or network."""

    def __init__(self, directory, repository):
        self.path = directory / RECEIPT
        self.repository = repository
        self.seen = None
        self.failed = None
        self.retry_after = 0.0

    def before_call(self, current):
        if not current.login.ready.is_set():
            return current
        try:
            status = self.path.stat()
        except OSError:
            return current
        key = (status.st_ino, status.st_mtime_ns, status.st_size)
        if key == self.seen or (
            key == self.failed and time.monotonic() < self.retry_after
        ):
            return current
        try:
            receipt = read(self.path)
            version = receipt["version"]
            if number(version) <= number(current.version):
                self.seen = key
                return current
            root = current.root.parent / version
            verify(root, receipt, self.repository, current.login.resource)
            candidate = load(current, root)
        except (Exception, SystemExit):  # noqa: BLE001 - optional adapter loading must never drop a request
            # Release import is a fault boundary. Never dispatch twice. Retry a
            # damaged checkout after a minute or a different receipt immediately.
            self.failed = key
            self.retry_after = time.monotonic() + RETRY_SECONDS
            return current
        self.seen = key
        with suppress(OSError, subprocess.SubprocessError):
            current.close()
        return candidate
