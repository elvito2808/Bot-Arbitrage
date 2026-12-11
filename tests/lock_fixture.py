"""Private host-lock surrogate for offline tests only."""
from contextlib import contextmanager
import os
from unittest.mock import patch


@contextmanager
def isolated_lock(directory):
    path = directory / "execution.lock"
    path.touch(exist_ok=False)
    path.chmod(0o640)
    with patch("execution_journal.EXECUTION_LOCK", path), patch("execution_journal.LOCK_OWNER", os.getuid()):
        yield path
