"""Test-runner-only host isolation tripwire; never imported by runtime services.

The VPS systemd release gate denies these installed paths. A clean development
host may instead report ENOENT, concealing tests that depend on real host state.
Fail on attempted reads/metadata access even if the tested code catches errors.
No privilege or process-wide production access is changed outside the test
runner. The installed systemd and seccomp restrictions remain authoritative.
"""
import errno
import os
import sys
from urllib.parse import unquote

# Includes the systemd release gate's installed data and control paths.
ROOTS = (
    "/etc/metis-bot", "/etc/metis-telegram", "/etc/bot-dashboard-workers",
    "/etc/bot-dashboard-notifications", "/var/lib/metis-bot",
    "/var/lib/metis-telegram", "/var/lib/bot-dashboard",
    "/var/lib/bot-dashboard-config", "/var/lib/bot-dashboard-maintenance",
    "/var/lib/bot-release-vault", "/run/metis-lifecycle", "/run/bot-arbitrage",
    "/run/metis-telegram", "/run/metis-events.sock", "/run/bot-dashboard-control",
    "/run/credentials", "/run/dbus", "/run/systemd/private",
    "/opt/metis-bot", "/opt/bot-arbitrage-web",
)


def deny_installed_paths():
    attempts = set()

    def check(value):
        if not isinstance(value, (str, bytes, os.PathLike)):
            return
        path = os.fsdecode(value)
        if path.startswith("file:"):
            path = unquote(path[5:].split("?", 1)[0])
        if not os.path.isabs(path):
            return
        path = os.path.normpath(path)
        if any(path == root or path.startswith(root + "/") for root in ROOTS):
            frame=sys._getframe(1)
            callers=[]
            while frame:
                name=os.path.basename(frame.f_code.co_filename)
                if name.endswith(".py") and name!="offline_paths.py" and (name.startswith("test_") or len(callers)<4):
                    callers.append(f"{name}:{frame.f_lineno} {frame.f_code.co_name}")
                frame=frame.f_back
                if len(callers)>=8:
                    break
            attempts.add((path," -> ".join(callers)))
            raise PermissionError(errno.EACCES, "Offline test tried installed path", path)

    def audit(event, args):
        if event in ("open", "sqlite3.connect", "os.listdir", "os.scandir",
                     "os.mkdir", "os.remove", "os.rmdir", "os.chmod", "os.chown"):
            check(args[0])
        elif event in ("os.rename", "os.link", "os.symlink"):
            check(args[0])
            check(args[1])

    # stat/lstat are not audited, including Path.exists on a clean host.
    def wrap(original):
        def guarded(path, *args, **kwargs):
            check(path)
            return original(path, *args, **kwargs)
        return guarded

    for name in ("stat", "lstat", "access", "readlink", "statvfs"):
        setattr(os, name, wrap(getattr(os, name)))
    sys.addaudithook(audit)
    return attempts


def verify(attempts):
    if attempts:
        print("TEST HOST ISOLATION FAILED:", file=sys.stderr)
        for path,caller in sorted(attempts):
            print(f"  {path}: {caller}",file=sys.stderr)
        return False
    return True
