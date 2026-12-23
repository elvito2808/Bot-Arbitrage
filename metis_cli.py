"""Operator entry point. Load each DEX only when its controls are used."""
from importlib import import_module
from pathlib import Path

DEXES = {"NetSwap": "dex.netswap.cli"}
DIAGNOSTICS = "worker_diagnostics"
ACTIONS = {"1": "start", "2": "stop", "3": "restart", "4": "status"}


def menu():
    if Path('/etc/metis-bot/installed').is_file():
        return import_module('owner_cli').menu()
    while True:
        entries = {str(i): item for i, item in enumerate(DEXES.items(), 5)}
        names = "\n".join(f"{key}. {name}" for key, (name, _) in entries.items())
        choice = input("BOT-ARBITRAGE\n\n1. Start Bot\n2. Stop Bot\n3. Restart Bot\n4. Bot Status"
                       f"\n\n{names}\n6. Read-only DEX diagnostics\n\n0. Exit\n> ").strip()
        if choice == "0":
            return
        if choice == "6":
            import_module(DIAGNOSTICS).menu()
            continue
        if choice not in entries and choice not in ACTIONS:
            continue
        selected = [entries[choice]] if choice in entries else entries.values()
        for name, module in selected:
            try:
                controls = import_module(module)
                if choice in ACTIONS:
                    controls.action(ACTIONS[choice])
                else:
                    controls.menu()
            except ImportError:
                print(f"{name} controls unavailable. Check installation and dependencies.")


if __name__ == "__main__":
    menu()
