"""Ubuntu bootstrap. Install the reviewed source tree, never checkout secrets."""
import fcntl
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
from tempfile import NamedTemporaryFile

SOURCE = Path(__file__).resolve().parents[1]
USERS = ("metis-bot", "metis-telegram")
UNITS = ("metis-bot.service", "metis-resume.service", "metis-telegram.service", "metis-telegram.socket")


def run(*args):
    subprocess.run(args, check=True)


def prerequisites():
    if os.geteuid() or not Path("/run/systemd/system").is_dir():
        raise SystemExit("Run with sudo on an Ubuntu systemd host.")
    release = Path("/etc/os-release").read_text().splitlines()
    if "ID=ubuntu" not in release or sys.version_info < (3, 11):
        raise SystemExit("Use Ubuntu 24.04 LTS or newer with Python 3.11+.")
    for unit in ("metis-bot.service", "metis-telegram.service", "metis-telegram.socket"):
        result = subprocess.run(["systemctl", "show", "-p", "ActiveState", "--value", unit],
                                capture_output=True, text=True)
        if result.stdout.strip() not in ("inactive", "failed"):
            raise SystemExit("Cannot verify idle units. Safely stop services and companion socket before updating.")
    run("apt-get", "update")
    run("apt-get", "install", "-y", "python3-venv", "python3-pip", "ca-certificates",
        "polkitd", "libseccomp2", "git", "build-essential", "python3-dev")


def users():
    for name in USERS:
        try:
            user = pwd.getpwnam(name)
        except KeyError:
            run("useradd", "--system", "--user-group", "--no-create-home",
                "--shell", "/usr/sbin/nologin", name)
            user = pwd.getpwnam(name)
        if (not user.pw_uid or not user.pw_gid or user.pw_shell not in ("/usr/sbin/nologin", "/bin/false")
                or set(os.getgrouplist(name, user.pw_gid)) != {user.pw_gid}):
            raise SystemExit("Unsafe existing service account. Review privileges.")
    if pwd.getpwnam(USERS[0]).pw_gid == pwd.getpwnam(USERS[1]).pw_gid:
        raise SystemExit("Service groups must be separate.")


def write(path, data, mode=0o644, *, initial=False, gid=0):
    if path.is_symlink():
        raise SystemExit("Unsafe installation path.")
    if initial and path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fchown(out.fileno(), 0, gid)
            os.fchmod(out.fileno(), mode)
            os.fsync(out.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def install(root=Path("/")):
    app, bot, tg = root/"opt/metis-bot", root/"etc/metis-bot", root/"etc/metis-telegram"
    state, companion = root/"var/lib/metis-bot", root/"var/lib/metis-telegram"
    system = root/"etc/systemd/system"
    fresh = not (bot/"journals.json").exists()
    if fresh and any(p.exists() and any(p.iterdir()) for p in (state, bot)):
        raise SystemExit("Missing manifest with existing installation. Preserve all history and investigate.")
    users()
    trader, messenger = map(pwd.getpwnam, USERS)
    for path, mode, owner, group in (
        (app, 0o755, 0, 0), (bot, 0o750, 0, trader.pw_gid),
        (tg, 0o700, 0, 0), (bot/"credentials", 0o700, 0, 0),
        (state, 0o750, trader.pw_uid, trader.pw_gid),
        (companion, 0o700, messenger.pw_uid, messenger.pw_gid),
    ):
        if path.is_symlink():
            raise SystemExit("Refusing symlink directory.")
        path.mkdir(parents=True, exist_ok=True)
        os.chown(path, owner, group)
        path.chmod(mode)
    for folder in (tg, bot/"credentials"):
        for item in folder.iterdir():
            if item.is_symlink() or not item.is_file() or item.stat().st_nlink != 1:
                raise SystemExit("Review credential directory contents.")
            os.chown(item, 0, 0)
            item.chmod(0o600)
    # Include runtime ABI data. Never copy .env, local RPC files, secrets or Git metadata.
    for directory in (app/".venv", app/"dex", app/"kucoin"):
        if directory.is_symlink() or (directory.exists() and
                (directory.stat().st_uid != os.geteuid() or directory.stat().st_mode & 0o022)):
            raise SystemExit("Unsafe existing application directory.")
    for pattern in ("*.py", "dex/**/*.py", "kucoin/**/*.py", "tools/*.py", "dex/**/*.json", "requirements.txt"):
        for source in SOURCE.glob(pattern):
            if source.is_symlink():
                raise SystemExit("Unexpected source link.")
            write(app/source.relative_to(SOURCE), source.read_bytes())
    python = app/".venv/bin/python"
    run("/usr/bin/python3", "-m", "venv", str(app/".venv"))
    run(str(python), "-I", "-m", "pip", "install", "--no-input", "-r", str(app/"requirements.txt"))
    run(str(python), "-I", "-m", "pip", "check")
    if fresh:
        for target, name in (("service.json", "metis-service.json"), ("balances.json", "paper-balances.json")):
            write(bot/target, (SOURCE/"examples"/name).read_bytes(), 0o640, initial=True, gid=trader.pw_gid)
        journals = {k: str(state/(k+".sqlite3")) for k in ("netswap", "kucoin")}
        write(bot/"journals.json", json.dumps(journals).encode(), 0o640, initial=True, gid=trader.pw_gid)
    write(bot/"readonly.env", b"# Managed account credentials are loaded by systemd.\n", 0o600, initial=True)
    for name in ("service.json", "balances.json", "journals.json", "readonly.env", "approved-mode"):
        path = bot/name
        if path.is_symlink():
            raise SystemExit("Unsafe configuration link.")
        if path.exists():
            private = name == "readonly.env"
            os.chown(path, 0, 0 if private else trader.pw_gid)
            path.chmod(0o600 if private else 0o640)
    files = {name: system/name for name in UNITS}
    files.update({"metis-bot.conf": root/"etc/tmpfiles.d/metis-bot.conf",
                  "49-metis-telegram.rules": root/"etc/polkit-1/rules.d/49-metis-telegram.rules",
                  "telegram.conf": system/"metis-bot.service.d/telegram.conf",
                  "setup.conf": system/"metis-bot.service.d/setup.conf",
                  "companion.conf": system/"metis-telegram.service.d/companion.conf",
                  "metis-bot": root/"usr/local/bin/metis-bot"})
    for name, target in files.items():
        write(target, (SOURCE/"deploy"/name).read_bytes(), 0o755 if name == "metis-bot" else 0o644)
    run("systemd-tmpfiles", "--create", str(files["metis-bot.conf"]))
    run("runuser", "-u", "metis-bot", "--", str(python), "-EsB",
        str(app/("service_setup.py" if fresh else "shared_service.py")),
        "initialize" if fresh else "verify")
    run("systemctl", "daemon-reload")
    run("systemd-analyze", "verify", *UNITS)
    # Direct boot activation would override an intentional Stop.
    run("systemctl", "disable", "metis-bot.service")
    run("systemctl", "enable", "metis-resume.service", "metis-telegram.socket", "metis-telegram.service")
    run("systemctl", "is-enabled", "metis-resume.service", "metis-telegram.socket", "metis-telegram.service")
    if (tg/"profile").is_file() or (tg/"token").is_file():
        run("systemctl", "start", "metis-telegram.service")
    write(bot/"installed", b"FINAL-SETUP-001\n", initial=True)
    print("Installation verified. Trading was not started. Use sudo metis-bot.")


def main():
    if os.geteuid():
        raise SystemExit("Use sudo ./install.sh.")
    with Path("/run/metis-install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        prerequisites()
        install()
    if sys.stdin.isatty() and sys.stdout.isatty():
        os.execl("/usr/local/bin/metis-bot", "metis-bot")


if __name__ == "__main__":
    main()
