"""Read-only, one-shot CLI diagnostics for non-Metis DEX modules.

This is deliberately separate from the managed trading service and its mode,
configuration, journals, credentials and execution controls.
"""
from importlib import import_module

CHECKS = {
    "MMFinance": "dex.mmfinance.worker",
    "QuickSwap": "tools.check_quickswap",
    "Ubeswap": "tools.check_ubeswap",
}


def check(name):
    """Run one published, read-only quote/inspection entrypoint."""
    if name not in CHECKS:
        raise ValueError("Unknown worker")
    try:
        if name == "MMFinance":
            # Never include the optional wallet/allowance simulation in the CLI.
            from dex.mmfinance.config import PAIR, RPC_URL
            from dex.mmfinance.worker import qualify
            from rpc import ReadOnlyRpc, RpcError
            import os
            import json
            result = qualify(ReadOnlyRpc(os.getenv("CRONOS_RPC_URL", RPC_URL)), pair=PAIR, account=None)
            print(json.dumps(result, indent=2))
            return 0
        return import_module(CHECKS[name]).main()
    except Exception as error:
        # Includes RPC validation failures; never fall back to a stale price.
        print(f"{name}: diagnostic unavailable ({type(error).__name__}: {error}). No quote available.")
        return 1


def menu():
    options = {"1": "MMFinance", "2": "QuickSwap", "3": "Ubeswap"}
    while True:
        choice = input(
            "\nREAD-ONLY DEX DIAGNOSTICS (single quote; no orders)\n"
            "1. MMFinance (Cronos)\n2. QuickSwap (Polygon)\n"
            "3. Ubeswap (Celo)\n0. Back\n> "
        ).strip()
        if choice == "0":
            return
        if choice in options:
            check(options[choice])


if __name__ == "__main__":
    menu()
