# METIS-VPS-CORR-001 | Offline corrective delivery

[Project Agent 0 instruction](https://github.com/elvito2808/Bot-Arbitrage/pull/13#issuecomment-7637981285) · [Registered mission](../missions/METIS-VPS-CORR-001.md)

PR 13 on `mission/metis-production-001`. Local HEAD, remote branch and PR head matched a9e84f8ead3b11c82cae402806b6bb43a25cd6a7 before editing. Implementation c16b5dfabbfa115ee946cac66fbc80961acdd517. The delivery comment on PR 13 records the verified SHA including this document and ROADMAP. No merge, main change, VPS access, live testing, real signing, orders, approvals, transfers or Normal activation.

## Disposition

|Package|Correction and evidence|
|---|---|
|VPS-01|All cooperating execution writers open the same pre-provisioned /run/bot-arbitrage/execution.lock on Linux. Exclusive nonblocking flock on a read-only descriptor works on local tmpfs. No creation by writers, unlink, replacement or path override. Check directory security, root ownership, regular file, mode, link count and inode. Offline tests patch private temporary paths.|
|VPS-02|tmpfiles d/f rules provision a root-owned 0750 directory and root:metis-bot 0640 file at install and reboot. The unit orders after tmpfiles and sees the host directory read-only under ProtectSystem=strict. No writable /tmp exception or service-private lock. Local state-directory lock remains separate.|
|VPS-03|Old completion-plus-interval scheduling allowed the frame to expire before a slow refresh completed. Start-to-start monotonic cadence is 1800 s for both modes and routes. Startup read, 5 s cycle/retry, 10 s quote TTL. A wake during a read invalidates its result. Failed or overdue Normal reads pause new admission until fresh. Complete or incomplete terminal execution requests immediate balances. Both failed keep periodic refresh. Unknown uses original identities. Real preflight still checks available funds.|
|VPS-04|Dry-Run reloads SQLite at startup, at expiry before assessment and immediately after each atomic fill. Concurrent cycles serialize. Failed inventory reload clears the frame. Independent diagnostic RPC and KuCoin clients cannot consume the price reader's slot. Optional account failures retry separately. Quote expiry and canonical checks remain.|
|VPS-05|Stage, error class, fixed reason, JSON location or errno and retry timing distinguish config, inventory, expiry, RPC, KuCoin and optional diagnostics. No raw exception payloads, endpoints or balance dumps in the new messages.|
|VPS-06|Menu 5 → 5 displays settings. Enter or 0 goes back. Empty value cancels an edit.|
|VPS-07|Menu 5 → 8 reports “No trades recorded yet.” for missing or zero-length trades.log. Existing trades remain viewable.|

[Owner accounting and outcomes](METIS-OWNER-SIMPLIFY-001.md) still apply except for the periodic interval. Defaults remain 50 METIS and 0.15 threshold per pair, aggregate 0.3% NetSwap/Metis including embedded pool fees and 0.1% KuCoin USDT. Shared reservations, nonce protection and no retries of failed legs or reversals remain. HBAR inactive. Normal on HOLD.

## Offline verification

226/226 passed in 2.356 s with socket creation denied by seccomp. All 216 baseline scenarios retained. Updated the obsolete 30 s default assertion, exercised diagnostics independently in the private-read tests and isolated existing lock users. Ten new cases cover lock security and contention, boot rules, both modes/routes, slow/failed/overdue refresh and recovery, post-trade interruption, SQLite failure, simultaneous cycles during stalled diagnostics, sanitization and CLI. Compilation, Pyflakes, pip check and whitespace checks passed.

```sh
env -i HOME=/workspace/work PATH=../venv/bin:/usr/bin PYTHONPATH=. ../venv/bin/python tools/run_offline_tests.py
../venv/bin/python -m compileall -q .
../venv/bin/pip check
../corr-lint/bin/pyflakes $(git diff --name-only a9e84f8 c16b5df | grep '\.py$')
git diff --check a9e84f8 HEAD
```

systemd-tmpfiles --create --dry-run with an isolated --root and fixture group reported both paths would be created. System-manager verification lacked /run/systemd permissions in the sandbox. systemd-analyze --user verify --man=no passed with the local interpreter substituted and systemd-tmpfiles-setup.service on the fixture unit search path. These checks do not establish VPS permissions, actual reboot behavior, profitability or elapsed soak.

Changed paths include deploy/metis-bot.conf, deploy/metis-bot.service, dex/netswap/config.py, examples/metis-service.json, execution_journal.py, metis_service.py, metis_normal.py, metis_cli.py, tests/lock_fixture.py, tests/test_execution_adapters.py, tests/test_metis_dual_pair.py, tests/test_metis_service.py, tests/test_trade_execution.py, tests/test_vps_corr.py, ROADMAP.md, README.md, project/missions/METIS-VPS-CORR-001.md and this file.

## Owner VPS upgrade and validation

Only after Agent 0 review. Use Bash with the existing code owner and sudo for administrative steps. Keep all wallets unfunded and mode Dry-Run. Stop all legacy writers and their supervisors on this host first, including any other checkout using the old path. Do not mix lock generations. Check for additional drop-ins, external journals, symlinks or mount points and include their real targets in the private backup. Never share credentials or backup contents.

```bash
set -euo pipefail
cd /opt/metis-bot
unit=metis-bot.service
sudo systemctl stop "$unit"
test "$(systemctl show -p ActiveState --value "$unit")" = inactive
systemctl show -p FragmentPath -p DropInPaths "$unit"
sudo lslocks -o PID,COMMAND,PATH
backup=$(sudo mktemp -d /var/backups/metis-vps-corr.XXXXXXXX)
echo "Private backup $backup"
sudo cp -a /etc/metis-bot /etc/systemd/system/metis-bot.service "$backup/"
sudo cp -a /var/lib/metis-bot "$backup/state"
drop=/etc/systemd/system/metis-bot.service.d
if sudo test -d "$drop"; then sudo cp -a "$drop" "$backup/"; fi
sudo python3 - "$backup" <<'PY'
import json, pathlib, shutil, sys
p = pathlib.Path("/etc/metis-bot/journals.json")
if p.exists():
    for index, name in enumerate(json.loads(p.read_text()).values()):
        source = pathlib.Path(name).resolve(strict=True)
        dest = pathlib.Path(sys.argv[1]) / ("journal-" + str(index))
        dest.mkdir()
        for suffix in ("", "-wal", "-shm", "-journal"):
            item = pathlib.Path(str(source) + suffix)
            if item.exists():
                shutil.copy2(item, dest / item.name)
PY
git rev-parse HEAD
test -z "$(git status --porcelain)"
test "$(git branch --show-current)" = mission/metis-production-001
read -rp 'Verified 40-character delivery SHA from PR 13 handoff: ' delivery
git fetch origin refs/heads/mission/metis-production-001
test "$(git rev-parse FETCH_HEAD)" = "$delivery"
git pull --ff-only origin mission/metis-production-001
test "$(git rev-parse HEAD)" = "$delivery"
```

If the VPS uses a detached or packaged checkout, deploy the same reviewed SHA using its existing release process, keeping /etc and /var/lib intact. Stop on any unexpected revision or dirty tree. Keep the prior root-owned or locally chowned /tmp/bot-arbitrage-execution.lock untouched, even if stale. Never unlink a held lock. Remove only the exact old single-path exception from the backed-up local drop-ins. Inspect any combined directives separately and preserve unrelated settings. The following commands assume the standard unit paths above.

```bash
if sudo test -d "$drop"; then
  sudo find "$drop" -maxdepth 1 -type f -name '*.conf' -exec sed -i \
    '\|^[[:space:]]*ReadWritePaths[[:space:]]*=[[:space:]]*/tmp/bot-arbitrage-execution\.lock[[:space:]]*$|d' {} +
fi
sudo install -m 0644 deploy/metis-bot.conf /etc/tmpfiles.d/metis-bot.conf
sudo systemd-tmpfiles --create /etc/tmpfiles.d/metis-bot.conf
sudo install -m 0644 deploy/metis-bot.service /etc/systemd/system/metis-bot.service
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/metis-bot.service
systemctl show "$unit" -p ReadWritePaths -p ReadOnlyPaths -p PrivateTmp
sudo stat -c '%U:%G %a %d:%i %n' /run/bot-arbitrage{,/execution.lock}
sudo -u metis-bot .venv/bin/python -B - <<'PY'
from execution_journal import execution_ownership
with execution_ownership() as held:
    assert held()
    try:
        with execution_ownership():
            raise SystemExit("duplicate lock unexpectedly acquired")
    except BlockingIOError:
        print("Shared lock contention OK")
PY
sudo .venv/bin/python -B - <<'PY'
from metis_cli import CONFIG, edit
from metis_service import config
before, _ = config(CONFIG)  # refuses saved Normal
edit(CONFIG, "balance_interval", "1800")
after, retry = config(CONFIG)
assert after.balance_interval == 1800 and after.mode == "Dry-Run"
assert after.usdc and after.usdc.balance_interval == 1800
print(after.mode, after.interval, retry, after.balance_interval, after.quote_validity)
PY
PYTHONPATH=. .venv/bin/python tools/run_offline_tests.py
```

Confirm root:metis-bot 750/640, no old writable exception, service account contention test, Dry-Run 5/5/1800/10, both pairs enabled, intended balances and 226 tests passing. The edit preserves other JSON controls and file ownership/mode. Do not replace balances.json, service.json, readonly.env, databases or journals with examples. If anything differs, keep the unit stopped and investigate.

```bash
sudo systemctl start "$unit"
systemctl show "$unit" -p ActiveState -p MainPID -p NRestarts -p UnitFileState
sudo journalctl -u "$unit" --since '10 minutes ago' --no-pager
sudo tail -n 80 /var/lib/metis-bot/logs/METIS/arbitrage_bot.log
sudo .venv/bin/python -B -m metis_cli
```

Verify startup and all four directions. Inspect menu 5 → 5 then Enter, 5 → 8 and 5 → 10. Observe at least one 1800 s boundary and compare fresh quotes, diagnostics, restart count and history. No trade is required if the threshold is unmet. On an owner-scheduled reboot check provisioning, permissions and existing boot policy again. Preserve enablement. Stop after validation and report redacted results to Agent 0. Only after corrected VPS validation may the owner start the final multi-day Dry-Run. For rollback stop all writers, preserve newest state, restore the reviewed code/unit/config together and reload systemd. Keep stopped until lock generation and history are reconciled. Never overwrite newer journals with backups.
