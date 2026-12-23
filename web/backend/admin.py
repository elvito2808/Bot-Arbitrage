"""Run locally as dashboard service user; no password in arguments or logs."""
import argparse
import getpass
import warnings
from pathlib import Path
from .auth import provision


def main():
    parser = argparse.ArgumentParser(description="Provision the local dashboard owner (admin)")
    parser.add_argument("state_dir", type=Path)
    args = parser.parse_args()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            value = getpass.getpass("New dashboard password (hidden): ")
            confirm = getpass.getpass("Confirm password (hidden): ")
        except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
            parser.exit(1, "A private interactive terminal is required.\n")
    if value != confirm:
        parser.exit(1, "Passwords do not match.\n")
    try:
        provision(args.state_dir, value)
    except (OSError, ValueError):
        parser.exit(1, "Cannot provision; check private directory, password length or existing owner.\n")
    print("Dashboard owner provisioned.")


if __name__ == "__main__":
    main()
