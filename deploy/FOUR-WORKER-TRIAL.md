# Four-worker Ubuntu read-only trial (Agent 0 handoff)

Source branch: `feature/four-worker-cli-readonly`, forked from `feature/celo-ubeswap-v2` at `9fbe7b0b70706872e465c87de581d5193b195ba9`.
Framework basis: AAF v0.2 commit `04e86fcba71291d4d1d14edb77787f9f9b35404c`.

## Important scope

- **NetSwap/Metis** keeps its existing managed **Dry-Run** service, paper balances, KuCoin comparison, logging and CLI. Its existing Normal mode can trade real assets. **Do not select Normal during this trial.**
- **MMFinance/Cronos** is a single *diagnostic quote* for 500 WCRO/USDC. It does not join the Metis scheduler and is not an executable quote/approved order.
- **QuickSwap/Polygon** is a one-shot ORBS/USDC.e V2 buy/sell quote, not an integrated worker service.
- **Ubeswap/Celo** is a one-shot 1000 CELO/mcUSD V2 buy/sell quote. The owner supplied replacement pool `0xb460f9ae1fea4f77107146c1960bb1c978118816` and mcUSD `0x918146359264c492bd6934071c6bd31c854edbc3` after the previous mcUSDxOLD pool failed the 1000 CELO liquidity check (162.12 CELO reserve on block 86115168). The replacement pool matches the configured Factory CREATE2 derivation. Live contract, reserves and Router checks on the replacement remain required. mcUSD is a Moola interest-bearing token, not an assumed USD equivalent.
- The three diagnostics use public RPC data only, no wallet, no KuCoin login, no approvals, no signing, no broadcast. A failed validation must produce **no quote**. Venue/proxy identity and live RPC behavior remain owner-test prerequisites. This work does not combine prices across unrelated assets/chains or claim arbitrage profitability.
- The only integration into the existing operator UI is a diagnostic submenu; no new trading mode, provider orchestration, daemon, live transaction flow or automatic periodic trading is introduced.

## New clean Ubuntu 24.04 host

Use a dedicated trial host if possible. Verify repository source before privileged installation. Do **not** overwrite a running or historical installation.

```bash
sudo apt-get update
sudo apt-get install -y git ca-certificates
git clone --single-branch --branch feature/four-worker-cli-readonly https://github.com/elvito2808/Bot-Arbitrage.git bot-arbitrage-trial
cd bot-arbitrage-trial
git rev-parse HEAD
git status --porcelain
# Compare HEAD with the published Agent 0 review handoff SHA before proceeding.
# Offline regression (requires requirements installed; installer sets up its own virtualenv):
sudo ./install.sh
```

The installer must only be run with verified source and on an idle managed host. It copies `worker_diagnostics.py`, three DEX modules, their JSON ABI resources, and `tools/check_*.py` into `/opt/metis-bot`. It keeps existing service settings/journals, and does not start the trading unit. Installation provisions the Telegram companion; consult `deploy/FINAL-SETUP.md` before first start.

```bash
sudo metis-bot
```

Within installed CLI:

- **5 Status:** inspect Metis service and Dry-Run mode.
- **6 Configuration:** existing NetSwap controls and profit settings.
- **7 Balances:** inspect/edit *paper* balances before initial Dry-Run Start.
- **2 Start:** start **Metis Dry-Run only** once mode is verified as Dry-Run. Telegram setup may be required.
- **8 Logs:** inspect Metis console, trade and error records.
- **11 Read-only DEX diagnostics:** select **1 MMFinance**, **2 QuickSwap**, or **3 Ubeswap** to obtain a *single* read-only quote on demand. **0 Back** returns to the main menu. The submenu never starts or stops another service.
- **3 Stop:** safe Metis stop after the trial.

For uninstalled source checkout, `python -B -m metis_cli` has **6 Read-only DEX diagnostics**; or run the standalone checks from the repository root with installed requirements:

```bash
env -u MMFINANCE_PUBLIC_ADDRESS .venv/bin/python -B -m dex.mmfinance.worker
.venv/bin/python -B -m tools.check_quickswap
.venv/bin/python -B -m tools.check_ubeswap
```

Those three commands read public RPC endpoints, are subject to RPC availability/quote expiry, and run no orders. Avoid exporting an optional wallet/account address for this trial. A custom Cronos endpoint may be provided locally via `CRONOS_RPC_URL`; Ubeswap's existing local configuration handles Celo endpoint selection. Do not send private endpoints/tokens in output.

## Offline verification on checkout

On Ubuntu with Python 3.12 and `libseccomp2`, in a venv with project requirements:

```bash
.venv/bin/python -B tools/run_offline_tests.py
.venv/bin/python -m pip check
git diff --check 9fbe7b0b70706872e465c87de581d5193b195ba9 HEAD
```

The added tests cover CLI dispatch, MMFinance `account=None`, diagnostic failure isolation, installed-module imports, independent peer-menu numbering and lazy diagnostics loading. Legacy CLI tests use temporary installation markers instead of reading the host marker. The full offline suite passed locally on Linux/Python 3.12 (350 tests), both with an absent marker and with a simulated installed-host marker; `pip check` reported no broken requirements. The owner subsequently reported 350/350 passing on the Ubuntu VPS and read-only MMFinance and QuickSwap quotes. The original Ubeswap pool failed its liquidity check; the owner supplied the replacement described above. After the replacement, the full local offline suite passed (351 tests) and `pip check` passed. A new VPS rerun and a live quote for the replacement pool are still pending. Validate code version, startup mode and outputs on the VPS before promoting anything. Never use live trading in this task.

## What to report after the trial

Provide sanitized `git rev-parse HEAD`, test summary, Metis status and 1-3 sample cycle log lines, plus the 3 diagnostics' chain, block/hash, pair, reserves, BUY/SELL and error reason when applicable. Do not send API keys, wallet private keys, signed material, private RPC URLs, Telegram tokens or credentials. Quote timestamps matter: stale data must not be presented as a current price.

For an existing managed installation, preserve service state and journals, use the safe Stop path, disable the Telegram companion/socket as described in `deploy/FINAL-SETUP.md`, and only then reinstall from a verified clean checkout. **Do not run this installer over an active trading unit.**
