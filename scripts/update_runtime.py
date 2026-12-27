"""Reusable Codex update scheduling. The package supplies its own release policy."""

import errno
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

INTERVAL_SECONDS = 30 * 60
RETRY_SECONDS = 60
CHECK_ERRORS = (
    AttributeError,
    OSError,
    ValueError,
    KeyError,
    TypeError,
    RuntimeError,
    subprocess.SubprocessError,
)


def codex_executable():
    command = shutil.which("codex.exe" if os.name == "nt" else "codex")
    if command:
        return command
    resources = Path("/Applications/Codex.app/Contents/Resources")
    for relative_path in (
        "codex-cli/CodexCLI.app/Contents/MacOS/codex",
        "codex",
    ):
        app = resources / relative_path
        if app.is_file() and os.access(app, os.X_OK):
            return str(app)
    raise RuntimeError("Не найден установленный Codex с поддержкой MCP OAuth.")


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


def failure_reason(error):
    # Never persist command arguments, stderr, credentials or repository URLs.
    if isinstance(error, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
        stage = "command"
        for action in ("list", "add", "clone", "init", "fetch", "show", "rev-parse"):
            if action in error.cmd:
                stage = ("codex-" if action in ("list", "add") else "git-") + action
                break
        if isinstance(error, subprocess.TimeoutExpired):
            return f"{stage} timeout"
        return f"{stage} exit-{error.returncode}"
    return type(error).__name__


class UpdateRunner:
    """One independent check at startup, then checks while the adapter is live."""

    def __init__(self, directory, entrypoint, update, codex):
        self.directory = directory
        self.entrypoint = Path(entrypoint).resolve()
        self.update = update
        self.codex = codex
        self.stamp = directory / "last-check"

    def seconds_until_check(self):
        try:
            with self.stamp.open("rb") as result:
                age = time.time() - os.fstat(result.fileno()).st_mtime
                completed = result.read(64).startswith((b"checked", b"updated "))
        except FileNotFoundError:
            return 0
        # Older plugins wrote an empty file *before* the operation.
        interval = INTERVAL_SECONDS if completed else RETRY_SECONDS
        return max(0, interval - age) if age >= 0 else 0

    def check(self):
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        with (self.directory / "update.lock").open("a+b") as lock:
            lock.seek(0)
            if not acquire_lock(lock) or self.seconds_until_check():
                return
            try:
                version = self.update(self.codex())
            except CHECK_ERRORS as error:
                self.stamp.write_text(
                    f"failed {failure_reason(error)}\n", encoding="utf-8"
                )
                raise
            self.stamp.write_text(
                f"updated {version}\n" if version else "checked\n", encoding="utf-8"
            )

    def launch_check(self):
        if self.seconds_until_check():
            return None
        # Never inherit MCP streams or use the replaceable package as our cwd.
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        return subprocess.Popen(
            [sys.executable, "-B", str(self.entrypoint)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=self.directory,
            start_new_session=os.name == "posix",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def schedule_checks(self, stop, process):
        while True:
            try:
                if process is not None:
                    process.wait()
                delay = self.seconds_until_check() or RETRY_SECONDS
            except CHECK_ERRORS:
                delay = RETRY_SECONDS
            if stop.wait(delay):
                return
            process = None
            try:
                if self.entrypoint.is_file():
                    process = self.launch_check()
                else:
                    # An older, still open session can outlive its package.
                    self.check()
            except CHECK_ERRORS:
                continue

    def start(self, stop):
        if stop.is_set():
            return
        try:
            # Spawn before even a short-lived connection can close the adapter.
            process = self.launch_check()
        except CHECK_ERRORS:
            process = None
        threading.Thread(
            target=self.schedule_checks,
            args=(stop, process),
            name="reporting-plugin-update",
            daemon=True,
        ).start()
