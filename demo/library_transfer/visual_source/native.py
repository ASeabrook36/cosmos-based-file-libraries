"""Attach hash-verified page evidence to the existing included-quota native session runner."""

import contextlib
import contextvars
import hashlib
import subprocess
from unittest.mock import patch

from demo.library_transfer.eval import study

ATTACHMENT = contextvars.ContextVar("source_page_image", default=None)


class CLI:
    def __getattr__(self, name):
        return getattr(subprocess, name)

    def run(self, cmd, *args, **kwargs):
        img = ATTACHMENT.get()
        if img and isinstance(cmd, list) and cmd[0] == "codex" and "exec" in cmd and "--output-schema" in cmd:
            path, expected = img
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                    raise ValueError("Image differs from the frozen source")
            if cmd[-1] != "-":
                raise ValueError("Unrecognized native input convention")
            cmd = [*cmd[:-1], "--image", str(path), "-"]
        return subprocess.run(cmd, *args, **kwargs)


@contextlib.contextmanager
def runner():
    with patch.object(study.native.live, "subprocess", CLI()):
        yield


@contextlib.contextmanager
def attachment(path, sha):
    token = ATTACHMENT.set((path, sha) if path else None)
    try:
        yield
    finally:
        ATTACHMENT.reset(token)
