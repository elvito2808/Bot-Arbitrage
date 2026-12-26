# FINAL-SETUP-001 r1 · Historical CLI-only installation and operation

**Existing F09/F10 dashboard VPS:** do not run this legacy installer. Use [the current deployment runbook](OWNER-UPDATE.md) instead.

Use this guide for the integrated installer. It supersedes the earlier manual unit,
credential, journal and boot instructions for managed installations. The current PR
is a draft. The owner trial uses the reviewed branch in Dry-Run only. Separate
owner acceptance precedes merging. Deployment from main comes after that merge.

## Clean owner trial

Use a clean Ubuntu 24.04 LTS system with systemd as PID 1, stock Python 3.12,
sudo, a private interactive terminal, working DNS, outbound HTTPS and synchronized
time. The bootstrap checks Ubuntu and Python 3.11 or newer. Only Ubuntu 24.04 is
the target for this trial. Use an account with read access to the repository.
Never put access tokens in clone URLs. Keep the checkout separate from /opt/metis-bot.

1. With BotFather create a dedicated bot, disable group joins and inline mode, and
   send /start privately to the bot. Use no other poller or webhook. Independently
   verify your numeric sender ID and private chat ID. For ordinary private Telegram
   chats these are the same positive ID. Keep the token in a secure password manager.
2. Use the full 40-character **verified PR head** in the Agent 0 handoff. The
   following commands stop on a mismatch. Review the checkout before running
   privileged code. Do not use a directory containing untracked scripts.

```sh
sudo apt-get update
sudo apt-get install -y git ca-certificates
git clone --single-branch --branch main https://github.com/elvito2808/Bot-Arbitrage.git metis-reviewed
cd metis-reviewed
git rev-parse HEAD
read -r -p 'Verified PR head from the delivery report: ' reviewed
test "$(git rev-parse HEAD)" = "$reviewed" && test -z "$(git status --porcelain)" && sudo ./install.sh
```

3. The installer provisions dependencies and accounts, initializes journals only
   on a clean installation, verifies unit files and enables the companion, socket
   and conditional boot helper. It opens the CLI on interactive success. A
   noninteractive installation returns without prompting. Reopen with
   `sudo metis-bot`. Trading remains stopped until explicit Start. No inbound
   network port or SSH session is needed to keep either service running.
4. Choose **5 Status** and verify Dry-Run and stopped intent. Choose **1 Select
   Mode → 1 Dry-Run** if necessary. Choose **7 Balances** to check or edit
   starting paper inventory. Defaults are zero. For a funded trial enter, for
   example, 500 simulated METIS and 5000 of each simulated stablecoin at NetSwap,
   then 500 simulated METIS and 5000 simulated USDT at KuCoin. Leave fields blank
   to retain existing amounts. These are paper entries only. No deposit is needed.
5. Choose **2 Start**. Enter the Telegram token, private chat ID and user ID at
   hidden prompts. No wallet or exchange key is requested. Correct invalid values
   when prompted. A blank secret cancels. Startup uses public market observations
   and paper inventory, with a zero address only for simulated transaction encoding.
   The existing Dry-Run session starts from configured balances on each launch.
6. Verify **5 Status**, **8 Logs** and private /start, /status, /config,
   /balance, /profit, /last_trade and /errors. Test unauthorized chat rejection.
   No opportunity or paper fill is guaranteed. Status gives observed evidence,
   which may be Unknown. A running process does not prove trading readiness.
7. In Dry-Run, test /stop_bot, /start_bot and /restart_bot with their one-use
   /confirm challenges. Check that the companion remains available after Stop.
   With owner authorization during the later trial, verify SSH disconnect and
   reboot once while running and once after a successful intentional Stop. Confirm
   mode and intent each time. Finish with **3 Stop** and verify inactive state.

```sh
sudo systemctl is-active metis-bot.service metis-telegram.service metis-telegram.socket
sudo systemctl is-enabled metis-resume.service metis-telegram.service metis-telegram.socket
sudo systemctl show metis-bot.service -p ActiveState -p Result -p InvocationID
sudo systemctl status metis-telegram.service --no-pager
```

An inactive trading unit after Stop is expected. The trading unit is deliberately
disabled for direct boot. The enabled resume helper starts it only with both the
running marker and approved mode. A completed explicit Stop removes running
intent. An OS shutdown retains it. Direct systemctl stop is not the owner Stop
protocol. Use the CLI or confirmed Telegram commands. If a safe boundary cannot
be reached, inspect service status and unresolved history. Do not force a restart,
delete a journal, replace the shared lock or retry an order.

## Menus and credentials

- **1 Select Mode** requires a verified safe stop for a running bot. Changing mode
  clears launch approval. The first Start in a newly selected mode is local.
  **2 Start**, **3 Stop**, **4 Restart**, **5 Status** use the existing unit.
  Restart while stopped follows Start checks. **0 Exit** leaves services alone.
- **6 Configuration** opens the existing NetSwap controls, validated setting
  editor, logs and profit history. **7 Balances** shows paper data in Dry-Run or
  reads account balances in Normal. **8 Logs** opens console, trades or errors.
  Keep logs private. **9 Telegram Settings** replaces the Telegram profile and
  restarts the independent companion. It is the correction path for a revoked
  saved token. An existing profile is reused without a blocking Telegram API
  check during trading starts.
- **Normal can execute real orders immediately. Do not start it during this trial.**
  For later authorized use, the first Normal Start checks Metis chain connectivity,
  derives the wallet from the private key and requests KuCoin Classic v3 API key,
  secret, passphrase and UID. Use only General and Spot permissions with an IP
  restriction. Do not grant withdrawal or transfer access. Read-only API identity
  and account checks validate UID and Spot access. Existing journals and execution
  locks remain authoritative. A missing Telegram profile is collected in either
  mode. **10 Update Normal credentials** requires stopped Normal mode. Restore
  the original wallet and UID for pending work. Credential editing requires the
  local CLI. No sensitive value belongs in a shell argument, Git, chat or support log.
- Credentials are persisted **unencrypted at rest** in atomic root-owned mode
  0600 profiles under /etc/metis-bot/credentials and /etc/metis-telegram, within
  0700 directories. Protect the host and storage. systemd passes separate
  credentials to the two users. The Telegram account has no trading group or
  trading secrets. The existing polkit rule allows only starting metis-bot.service.
  Stop and restart use expiring requests bound to the current invocation.
- Telegram notifications, logging limits and known delivery and attribution
  constraints are described in [the Telegram guide](TELEGRAM.md#menu-and-interpretation).
  Do not repeat that guide's earlier manual installation steps.

## Reinstall and failure handling

Use a maintenance window. Safely stop trading from the CLI, verify inactive state
and stop the companion with its socket together before replacing files.

```sh
sudo systemctl stop metis-telegram.service metis-telegram.socket
sudo ./install.sh
```

Use the newly verified clean checkout for each update. Reinstallation preserves
credentials, service and paper settings, history, outbox, replay state and the
existing intent. It starts only an already configured companion. Explicitly
start trading again if desired. A missing manifest alongside existing state,
a missing journal, unsafe accounts, active units or failed verification require
local inspection. The installation is not an all-files transaction. Never repair
an interrupted setup by clearing state. Restore the reviewed application and
units under the same safe-stop conditions, preserving both /etc directories
and both /var/lib directories. Inspect journal and credential issues privately.
