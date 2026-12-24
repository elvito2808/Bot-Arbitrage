"""One fixed root-owned lock per worker, shared by local operator channels.

No lock file is created by a controller. Installation provisions the inode.
Nonblocking acquisition prevents queued stale operations; reentrancy is only
within the same thread (CLI -> cooperative Telegram control).
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
from threading import local

LOCK_DIR = Path("/run/metis-lifecycle")
NETSWAP_LOCK = LOCK_DIR / "metis_netswap.lock"
_held = local()


@contextmanager
def lifecycle_lock(path=NETSWAP_LOCK, *, owner_uid=0):
    path = Path(path)
    held = getattr(_held, "paths", set())
    key = (os.getpid(), path)
    if key in held:
        yield
        return
    parent = path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != owner_uid or parent.st_mode & 0o022:
        raise PermissionError("Invalid lifecycle lock directory")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner_uid or
                info.st_nlink != 1 or info.st_mode & 0o022):
            raise PermissionError("Invalid lifecycle lock file")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _held.paths = held | {key}
        try:
            yield
        finally:
            _held.paths = held
    finally:
        os.close(fd)
