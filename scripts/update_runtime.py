"""Reusable Codex update scheduling. The package supplies its own release policy."""

import errno
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

INTERVAL_SECONDS = 24 * 60 * 60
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
    """Run a due check after use, sharing the deadline across a profile."""

    def __init__(self, directory, entrypoint, update, codex):
        self.directory = directory
        self.entrypoint = Path(entrypoint).resolve()
        self.update = update
        self.codex = codex
        self.stamp = directory / "last-check"
        self.next_attempt = 0.0
        self.last_read = 0.0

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

    def reserve_launch(self):
        # A burst of calls in different chats should start just one worker.
        # Release the lock before spawning. The child takes it again in check().
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        with (self.directory / "update.lock").open("a+b") as lock:
            lock.seek(0)
            if not acquire_lock(lock) or self.seconds_until_check():
                return False
            launch = self.directory / "last-launch"
            try:
                age = time.time() - launch.stat().st_mtime
            except FileNotFoundError:
                age = RETRY_SECONDS
            if 0 <= age < RETRY_SECONDS:
                return False
            # A crashed launcher cannot block the next eligible request forever.
            launch.touch()
            return True

    def launch_check(self):
        # Never inherit MCP streams or use the replaceable package as our cwd.
        return subprocess.Popen(
            [sys.executable, "-B", str(self.entrypoint)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=self.directory,
            start_new_session=os.name == "posix",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def check_retired(self):
        # An older, still open session can outlive its package.
        try:
            self.check()
        except CHECK_ERRORS:
            pass

    def start(self, stop):
        # The adapter dispatches calls sequentially. In the common case the
        # deadline is in memory and no file, thread or process is touched.
        now = time.time()
        if self.last_read <= now < self.next_attempt or stop.is_set():
            return
        self.last_read = now
        self.next_attempt = now + RETRY_SECONDS
        try:
            delay = self.seconds_until_check()
            if delay:
                self.next_attempt = now + delay
                return
            if not self.reserve_launch():
                return
            # Spawn before the adapter can close. The short-lived thread only
            # reaps the detached worker, it never schedules another check.
            if self.entrypoint.is_file():
                work = self.launch_check().wait
            else:
                work = self.check_retired
            threading.Thread(
                target=work, name="reporting-plugin-update", daemon=True
            ).start()
        except CHECK_ERRORS:
            # A later call can retry without holding up the current reply.
            pass
