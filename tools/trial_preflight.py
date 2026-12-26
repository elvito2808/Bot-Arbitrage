"""Read-only check of the F09-A/F08 trial mode.

The approved-mode marker is an explicit start authorization, not the
configured mode. F09-A intentionally disarms it before installing.
"""
import json
from pathlib import Path
import stat


def verify_trial_mode(bot: Path) -> None:
    config = bot / "service.json"
    if not stat.S_ISREG(config.lstat().st_mode):
        raise ValueError("Invalid service configuration file")
    settings = json.loads(config.read_text())
    if not isinstance(settings, dict) or settings.get("mode") != "Dry-Run":
        raise ValueError("Trial requires configured Dry-Run")
    approval = bot / "approved-mode"
    try:
        info = approval.lstat()
    except FileNotFoundError:
        # Disarmed is the expected F09-A trial state. Never create approval.
        return
    if not stat.S_ISREG(info.st_mode) or approval.read_text().strip() != "Dry-Run":
        raise ValueError("Conflicting trial start approval")


def main():
    try:
        verify_trial_mode(Path("/etc/metis-bot"))
    except (OSError, ValueError, UnicodeError):
        raise SystemExit("Trial mode verification failed; use local controls to select Dry-Run and safely stop.")
    print("Trial Dry-Run verified (disarmed or Dry-Run approval).")


if __name__ == "__main__":
    main()
