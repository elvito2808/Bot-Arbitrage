"""Operator entry point. Load each DEX only when its controls are used."""
from importlib import import_module
from pathlib import Path

DEXES = {"NetSwap": "dex.netswap.cli"}
DIAGNOSTICS = "worker_diagnostics"
SHARED = "shared_operator"
INSTALLED_MARKER = Path("/etc/metis-bot/installed")
ACTIONS = {"1": "start", "2": "stop", "3": "restart", "4": "status"}


def diagnostics_menu():
    """Load the cross-DEX dispatcher only on explicit operator selection."""
    import_module(DIAGNOSTICS).menu()


def shared_menu():
    import_module(SHARED).menu()


def menu():
    if INSTALLED_MARKER.is_file():
        return import_module("owner_cli").menu(diagnostics=diagnostics_menu,shared=shared_menu)
    while True:
        entries = {str(i): item for i, item in enumerate(DEXES.items(), 5)}
        diagnostic_choice = str(5 + len(entries))
        names = "\n".join(f"{key}. {name}" for key, (name, _) in entries.items())
        choice = input("BOT-ARBITRAGE\n\n1. Start Bot\n2. Stop Bot\n3. Restart Bot\n4. Bot Status"
                       f"\n\n{names}\n{diagnostic_choice}. Read-only DEX diagnostics\n\n0. Exit\n> ").strip()
        if choice == "0":
            return
        if choice == diagnostic_choice:
            diagnostics_menu()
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
