"""Run locally as dashboard service user; no password in arguments or logs."""
import argparse
import base64
import secrets
import getpass
import warnings
from pathlib import Path
from .auth import provision, AuthStore


def main():
    parser = argparse.ArgumentParser(description="Provision the local dashboard owner (admin)")
    parser.add_argument("state_dir", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--enroll-mfa", action="store_true")
    group.add_argument("--replace-mfa", action="store_true")
    args = parser.parse_args()
    if args.enroll_mfa or args.replace_mfa:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                store = AuthStore(args.state_dir)
                password = getpass.getpass("Existing dashboard password (hidden): ")
                with store.connect() as db:
                    if not store._password_ok(db,password):
                        raise ValueError()
                    if bool(db.execute("SELECT 1 FROM mfa").fetchone()) != args.replace_mfa:
                        raise ValueError()
                seed = secrets.token_bytes(20)
                key = base64.b32encode(seed).decode()
                print("Add a time-based account in your authenticator: Bot-Arbitrage / admin")
                print("Setup key:", key, flush=True)
                otp = getpass.getpass("Current six-digit code (hidden): ")
                store.enroll(password,seed,otp,replace=args.replace_mfa)
            except (OSError,ValueError,getpass.GetPassWarning,EOFError,KeyboardInterrupt):
                parser.exit(1,"MFA setup failed; existing settings unchanged.\n")
        print("MFA enabled. All old sessions revoked. Wait for the next code before sign-in.")
        return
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
