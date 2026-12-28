"""Resume only the previously approved, unchanged mode under the lifecycle lock."""
import os
import subprocess

from lifecycle_lock import lifecycle_lock


def resume():
    from dex.netswap import cli
    from service_setup import BOT, STATE
    with lifecycle_lock():
        if not (STATE/"running").is_file() or not (BOT/"approved-mode").is_file():
            return False
        mode = cli.config(cli.CONFIG)[0].mode
        if mode not in ("Dry-Run", "Normal") or (BOT/"approved-mode").read_text().strip() != mode:
            return False
        from shared_control import selected, approved, paper_bound, journal_binding
        if selected():
            if not approved(BOT,mode):
                return False
        elif paper_bound(STATE) or journal_binding(STATE)[0] is not None:
            return False
        state = cli.service_state()
        if state == "active":
            return True
        if state not in ("inactive", "failed"):
            return False
        # Boot resume preserves existing authorization, never generates it.
        subprocess.run(["/usr/bin/systemctl", "--no-ask-password", "start", "metis-bot.service"],
                       check=True, timeout=60, capture_output=True)
        return cli.service_state() == "active"


def main():
    if os.geteuid() != 0:
        raise SystemExit("Require the root-owned resume service")
    try:
        if resume():
            return
    except Exception:
        pass
    raise SystemExit("Resume not verified. Check approved mode and service state.")


if __name__ == "__main__":
    main()
