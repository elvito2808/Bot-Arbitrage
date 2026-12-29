# Owner CLI — independent cycle controls

Run `sudo metis-bot` on the existing VPS after the reviewed release is
activated. No commands from this guide run automatically.

```
BOT-ARBITRAGE
1. Start
2. Stop
3. Restart
4. Status
5. Workers
6. KuCoin
7. Balances
8. Telegram Settings
9. Exit

WORKERS
1. NetSwap
2. QuickSwap
3. MMFinance
4. Ubeswap
0. Back

NETSWAP / QUICKSWAP / MMFINANCE / UBESWAP
1. Select Mode (Normal or Dry-Run)
2. Start
3. Stop
4. Restart
5. Status
6. Configuration
7. Console
8. Arbitrage Log
9. Error Log
10. Profit
0. Back
```

Main Start/Stop/Restart affect the group; the selected Worker's controls
only affect its logical cycle. The NetSwap and QuickSwap execution threads
share a host and one coordinator, price producer, account reservation
policy and financial exclusion gate. Start on a stopped host starts the
host with only the requested Worker enabled. Stop waits for its cycle and
any durable pending transaction to reconcile; the last Stop stops the host.
Restart drains first, then starts a new generation of the same Worker.
No forced termination, automatic trade replay, or implicit order
authorization. Each mode can be selected while that Worker is stopped.
The root-owned independent intent and service-owned acknowledgement bind
each command to its observed generation and host invocation; unknown
outcomes are not reported as success.

The existing trial service remains Dry-Run-capable only. Normal capability
for both networks and a shared account is an existing owner-local VPS
provisioning step, not a transaction permission granted by this change.
Once the approved host is Normal-capable, it may run different modes for
the two Workers. This uses separate real and hypothetical inventory.
Never disable the trial guard to test the CLI. MMFinance and Ubeswap remain
read-only and have no arbitrage transaction history or trading-mode
selection. On legacy active Normal without independent intent, first
cooperatively stop the old group before adopting the new control.
Risk, RPC, and shared plan configuration still use the existing
stopped-host approval rules. The aggregated web financial view remains
single-mode (NetSwap mode); per-worker CLI Profit filters its actual
selected mode and worker routes. The two modes are not combined into
a financial summary.

Console (7) follows new lines continuously, not a 50-line snapshot.
NetSwap uses the original owner-approved METIS-LOG-FORMAT-001 multiline
cycle output: DEX pairs, KuCoin prices, the two directions with exact
totals and profit, and the eligibility/incomplete result. Independent
route observations are combined only for matching contemporaneous cycles;
if one is absent the report is incomplete, without stalling either route.
QuickSwap uses the owner's analogous multiline single-pair cycle layout:
Starting, Quickswap Orbs_USDC.e prices, KuCoin Orbs/USDT prices, Sell
Quickswap / Buy KuCoin, Buy Quickswap / Sell KuCoin, and the cycle result.
The displayed DEX unit prices and DEX-only totals include the approved
fixed network cost; KuCoin observed unit prices precede its fee, as for
NetSwap. The directional cost, proceeds and profit include costs/fees
from the actual engine evaluation (estimated in Dry-Run, bounded in
Normal). Even if the KuCoin frame is missing, display the available DEX
final prices/totals; missing data are labelled unavailable and a skipped
or failed cycle is never reported as No Arbitrage. Both unit prices use
ten decimal places for ORBS, totals/profit six. Producer errors use fixed
stage and failure classifications (no provider secrets).
Ctrl+C returns from the stream without stopping the Worker. Open
separate SSH terminals for simultaneous consoles. For shared execution:
```bash
sudo -u metis-bot tail -n 0 -F /var/lib/metis-bot/logs/METIS/arbitrage_bot.log
sudo -u metis-bot tail -n 0 -F /var/lib/metis-bot/logs/QUICKSWAP/arbitrage_bot.log
```
NetSwap may additionally use `METIS_USDC/arbitrage_bot.log` in the same
logs directory when configured. Read-only peer consoles use the fixed
systemd unit journal. Options 8 and 9 follow trade and error streams;
option 10 reads the selected Worker's recorded profit only.

The existing 15-second independent KuCoin producer, owner-approved fee
policy, shared balance allocation, and current execution economics are
unchanged. No live transaction or server deployment is performed by tests.
When rolling back to a release before independent worker control, the
older release does not understand per-worker intent: keep the host stopped
and disarmed until the owner explicitly chooses the desired old mode.
