# Owner procedure for TELEGRAM-NOTIFY-001

These are later owner steps. Keep the PR on hold until separate acceptance.
Use a supported Linux system with systemd credentials, polkit with JavaScript rules,
Python 3.10+ at /usr/bin/python3 and the existing METIS installation described in README.
Use a maintenance window with the bot safely stopped, no active execution and reconciled journals.
If uncertain, leave the service and journals alone and follow existing recovery procedures.
Never remove locks, databases or paper history to get a clean start.

## Prepare

1. Verify the approved PR SHA against GitHub and deploy the reviewed tree to /opt/metis-bot
   using the existing release process. Keep code root-owned, readable but unwritable by
   both services. Keep all credentials outside the checkout. Preserve the existing bot
   virtual environment, account permissions, configuration and state. No new Python
   dependencies are needed by the companion. Confirm the existing configuration is
   Dry-Run for the owner trial. Starting the configured service in Normal can trade.
2. Create a dedicated bot with BotFather, disable group joins and inline mode, and
   initiate a private conversation. Use a fresh bot without a webhook or another poller.
   Obtain the numeric sender and private chat IDs independently from a trusted source.
   Never send credentials in chat or paste tokens in a shell command, URL, ticket or report.
3. As the VPS administrator, run these steps once. Supply the two numeric IDs as
   OWNER_USER_ID and OWNER_CHAT_ID, one assignment per line in owner.env.
   Put only the token on one line in token. Use a secure editor with backups and swap disabled.

```sh
useradd --system --user-group --no-create-home --shell /usr/sbin/nologin metis-telegram
install -d -m 0700 /etc/metis-telegram
install -m 0600 /dev/null /etc/metis-telegram/owner.env
install -m 0600 /dev/null /etc/metis-telegram/token
vi -n /etc/metis-telegram/owner.env
vi -n /etc/metis-telegram/token
id metis-telegram
```

The account must have no supplementary trading, journal, administrator or Docker groups.
Verify it cannot read /etc/metis-bot, trading state or any account secrets. Restrict
outbound access as appropriate to DNS and Telegram HTTPS. No inbound network listener is needed.

## Install and start

Run from the reviewed checkout as administrator. The local datagram socket accepts
the bot group and verifies kernel sender UID. systemd must pass file descriptor 3.
Only the start verb for the exact trading unit is granted via polkit. Stop and restart
are cooperative, using a short-lived invocation-specific request in /run/metis-telegram.

```sh
cd /opt/metis-bot
install -m 0644 deploy/metis-telegram.socket deploy/metis-telegram.service /etc/systemd/system/
install -D -m 0644 deploy/telegram.conf /etc/systemd/system/metis-bot.service.d/telegram.conf
install -m 0644 deploy/49-metis-telegram.rules /etc/polkit-1/rules.d/
systemctl daemon-reload
systemd-analyze verify metis-telegram.socket metis-telegram.service metis-bot.service
systemctl enable --now metis-telegram.socket metis-telegram.service
systemctl is-enabled metis-bot.service
systemctl status metis-telegram.socket metis-telegram.service
```

Preserve the existing trading unit's boot policy. In the owner trial, check /start
and /status before requesting /start_bot. Confirm only after verifying Dry-Run on
the host. Check the service mode again with /config. Verify an unauthorized account
gets no response. Check profitable and unfunded notifications, timestamps, paper
balances and final results against the paper ledger. Do not induce live orders.
Test /stop_bot and /restart_bot in Dry-Run and verify /status remains available.
Compare the unit state and invocation with systemctl show metis-bot.service.
Record results without credentials or personal IDs for separate owner acceptance.

## Menu and interpretation

- /start and /help list commands. /status reports systemd state with last observed mode.
  Before the first bot event mode is unknown. Metis and KuCoin each show the UTC
  time and outcome of the latest observed read. The companion uses existing quote,
  book and balance reads, including valid cached data. It makes no connectivity probe.
  Missing evidence, observations at least 60 seconds old, future timestamps, an
  inactive service or an unverified service invocation give Unknown. A successful
  read does not prove trading readiness. Readiness is explicitly Unknown.
- /config shows last reported sizes, enabled routes, intervals and thresholds.
  /balance shows last observations with UTC time. /profit shows the last trade's
  attributed USDT result. /last_trade includes the detailed report. Paper and
  Normal data are separate. No command edits configuration.
- /logs, /trade_logs and /error_logs show structured service/opportunity, trade and
  error history. Use e.g. /logs 50. Default 20, maximum 100. Raw log files, exception
  strings, wallet identifiers, command arguments and credential files are excluded.
  /errors lists current consecutive counts. Alerts occur at 21, 42, 63 and so on.
- /start_bot, /stop_bot and /restart_bot require a fresh /confirm followed by the
  random code within 60 seconds. A new request replaces the previous challenge.
  Stop/restart wait for a cycle boundary and a clear execution journal. Unresolved
  work continues under existing reconciliation. On blocked, expired or ambiguous
  results inspect /status, the existing CLI and the local journal before retrying.
  Never force termination. Existing Dry-Run session initialization still applies.
- Pending means insufficient evidence. The Normal reference is matched KuCoin gross
  fill VWAP. If the optional valuation is absent, a validated matched order can
  supply the price from absolute gross funds divided by filled METIS. Missing or
  contradictory evidence leaves profit Pending. Dry-Run uses the simulated KuCoin leg. Missing stablecoin coverage,
  missing price, a transfer or a conflicting observation can leave profit Pending.
  For both stablecoins use an existing installation with both routes observed.
  Do not enable a trading route just to get a report.
- The private SQLite outbox survives network failures and restarts. Up to 1000
  messages are retained. The lowest-priority oldest message is dropped first.
  Compare event IDs on ambiguous sends. Check journalctl -u metis-telegram.service
  and journalctl -u metis-bot.service locally for drops and failures. Loss before
  local ingestion is possible. There is no trading-journal replay by Telegram.

## Updates, credential rotation and rollback

For updates, confirm an idle reconciled service, back up configuration and state
securely, stop the companion and socket together, install the reviewed version,
repeat the unit and rule installation, reload and verify, then start socket and
companion. Preserve /var/lib/metis-telegram including replay state. Recheck mode
before any authorized bot start. For token rotation revoke the old token with
BotFather, replace the protected token file and restart only metis-telegram.service.
For rollback with trading safely stopped, disable and stop both companion units,
remove only the Telegram drop-in and polkit rule installed above, restore the
previous reviewed release, reload systemd and verify the original unit. Retain all
journals and state. Never share raw logs or credentials for troubleshooting.
