# FINAL-SETUP-001 r1 · Consolidated delivery to Project Agent 0

**CP-FINAL-SETUP-REL-001 · Offline implementation complete. Draft PR #19. Merge HOLD.**

- Repository elvito2808/Bot-Arbitrage, existing branch feature/telegram-notifications.
- Main baseline dddca8a7e7de866aea1071541d191db621dd01fe.
- Reviewed Telegram baseline 4cc92457aa992262e32182fb2ca3e6af9c257929.
- [Authorized release](../missions/FINAL-SETUP-001.md) 0e6979573d0e0e639227ec568717549a8cd6a476.
- Verified remote implementation 5bd9957ffb8c18aa2ef6342258992fccdecf82e0.
  The subsequent documentation commit is identified by its exact SHA on
  [PR #19](https://github.com/elvito2808/Bot-Arbitrage/pull/19) and in the handoff.
- [Owner installation and Dry-Run instructions](../../deploy/FINAL-SETUP.md).
  [Telegram dependency evidence](TELEGRAM-NOTIFY-001.md) and
  [conditional review](https://github.com/elvito2808/Bot-Arbitrage/pull/19#issuecomment-7845023541).

## Work packages and changed files from release

| Package | Delivery |
|---|---|
| FS-W01 | Verified release on the existing branch and retained draft PR #19 |
| FS-W02 | Integrated metis_cli.py, dex/netswap/cli.py and metis_telegram.py |
| FS-W03 | install.sh and deploy/install.py automate installation with idle-unit checks |
| FS-W04 | Installer provisions Ubuntu packages, virtual environment, requirements, runtime ABIs and pip check |
| FS-W05 | Separate non-login users, restricted groups, directory and credential permissions |
| FS-W06 | owner_cli.py, deploy/metis-bot and existing NetSwap menu provide unified controls |
| FS-W07 | service_setup.py, kucoin/transport.py and dex/netswap/normal.py validate profiles, UID, account access and pending ownership |
| FS-W08 | metis_service.py and owner_cli.py use public observations and paper inventory without private diagnostics |
| FS-W09 | Telegram onboarding, owner validation, credential rotation and scoped replay watermarks |
| FS-W10 | Atomic profile replacement and separate systemd credential sources in deploy/companion.conf and existing bot unit |
| FS-W11 | CLI and Telegram share fixed service controls. notify_events.py handles cooperative invocation-bound requests |
| FS-W12 | deploy/metis-resume.service and deploy/setup.conf gate reboot and enforce selected mode |
| FS-W13 | tests/test_final_setup.py exercises temporary installation, imports, SQLite initialization and reinstall |
| FS-W14 | Same suite covers access, controls, credentials, offline pipeline and reboot state alongside all baseline tests |
| FS-W15 | README.md, deploy/FINAL-SETUP.md, this project/evidence/FINAL-SETUP-001.md and PR handoff |

## Verification

A clean git archive of the implementation passed **290/290** with no failures,
errors or skips. This includes 237 original tests, 29 Telegram tests and 24
new setup tests. Linux libseccomp denied socket and socketpair creation before
discovery. The existing suites include simulated venue reconciliation, security,
replay and restart paths. The installer fixture writes real temporary files,
imports the installed modules in a child process and initializes and checks real
SQLite schemas under isolated locks. Host users, account ownership changes,
system commands, provider requests and service state are simulated. No live
orders, signing, approvals, transfers, real credentials or VPS operations.

Reproduce with repository requirements, Python 3.12 and libseccomp.so.2 installed.

```sh
snapshot=$(mktemp -d)
git archive HEAD | tar -xf - -C "$snapshot"
(cd "$snapshot" && python tools/run_offline_tests.py)
git diff --check 0e6979573d0e0e639227ec568717549a8cd6a476 HEAD
git ls-remote origin refs/heads/feature/telegram-notifications refs/heads/main
```

Both launchers passed sh -n. The uninstalled workspace lacks the target
/opt/metis-bot/.venv/bin/python. A temporary copy of all units and drop-ins
passed systemd-analyze --user verify with only that executable replaced by
/usr/bin/python3. The installer verifies the original units on the target.
This Linux workspace is Debian. Actual Ubuntu package installation, systemd
credential loading, polkit permissions, external APIs, SSH disconnect and
physical reboot remain owner trial items.

## Acceptance matrix

All rows are offline findings. Operational acceptance remains open. Test names
below omit the test_ prefix. FS-AC01–05 include mocked host operations.

| Criterion | Offline result and evidence |
|---|---|
| FS-AC01 | Pass in fixture. clean_install_and_runtime_imports, installer_ubuntu_prerequisites_and_active_refusal |
| FS-AC02 | Pass in command trace. apt prerequisites, venv, pinned requirements and pip check |
| FS-AC03 | Pass. dedicated_nonlogin_accounts and temporary directory modes |
| FS-AC04 | Pass in fixture. Unit, socket, drop-in, tmpfiles, fixed polkit and enable operations |
| FS-AC05 | Pass. installer_cli_only_after_success_interactive |
| FS-AC06 | Pass. No trading start command or initial approval/running marker |
| FS-AC07 | Pass. mode_change_requires_verified_stop_and_new_start |
| FS-AC08 | Pass. first_normal_collects_and_reuses_all and derived wallet match |
| FS-AC09 | Pass. dry_first_start_and_reuse and managed_paper_pipeline_without_private_reads |
| FS-AC10 | Pass. First starts collect Telegram in both modes. telegram_wrong_owner_and_chat |
| FS-AC11 | Pass. Hidden prompts and no_insecure_terminal_fallback |
| FS-AC12 | Pass. correction_atomicity_and_no_echo and protected profile modes |
| FS-AC13 | Pass. Read-only UID, permission and input checks. failed_checks_do_not_arm_normal |
| FS-AC14 | Pass. Both first-start tests repeat Start without secret prompts |
| FS-AC15 | Pass by unit review. Service manager owns both processes independently of terminal |
| FS-AC16 | Pass with mocked manager. cli_active_operations_use_cooperative_control, first Start and nested dispatch |
| FS-AC17 | Pass. Existing confirmed controls and Telegram tests plus drain_stop_restart_reboot |
| FS-AC18 | Pass in state model. Intent survives restart and clears on safe Stop. managed_start_rejects_stale_mode_and_missing_bundle |
| FS-AC19 | Pass. pending_requires_original_accounts, missing_history_never_reinitialized and existing recovery regressions |
| FS-AC20 | Pass. reinstall_preserves_state_and_secrets compares file content before and after |
| FS-AC21 | Pass. All 29 prior Telegram tests and telegram_rotation_keeps_replay_history |
| FS-AC22 | Pass by diff review and regression. No change to trade selection, fees, volumes, thresholds, order policy or profit calculation |
| FS-AC23 | Pass offline. Credential prompts, sanitized diagnostics, atomic files, separate service identities and no secret arguments |
| FS-AC24 | Pass. 266 prior plus 24 new tests, all 290 socket-blocked |
| FS-AC25 | Complete. Clean owner procedure, validation, continued operation and reinstall documented |

## Owner handoff and limitations

Follow [the complete owner procedure](../../deploy/FINAL-SETUP.md) on the
verified PR head. Use a clean Ubuntu 24.04 checkout of the reviewed branch,
verify HEAD against the handoff, run `sudo ./install.sh`, confirm stopped
Dry-Run with **5**, configure paper balances with **7**, then **2 Start** and
enter only Telegram credentials. Reopen with `sudo metis-bot`. Verify private
commands, companion independence and both reboot cases. Finish with **3 Stop**.
Do not start Normal in this trial.

- Boot uses a separate enabled resume helper. Direct trading-unit boot is
  disabled. Mode selection clears authorization for the prior mode. First Start
  after selection must be local. Successful cooperative Stop clears intent.
  An unresolved cycle can block Stop. Inspect status and journals before retrying.
- Secrets are protected filesystem records, unencrypted at rest. Restrict host
  access. A revoked Telegram token requires local replacement. Reused Telegram
  settings do not gate trading on Telegram reachability. Normal rechecks account
  identity and permissions. Provider outages can prevent Normal startup. Valid
  credentials and an active service cannot prove market or execution readiness.
- Reinstall requires idle units and intact history. Never recreate missing
  journals or reset locks. Application installation is not an all-files transaction.
- Telegram pre-ingestion loss, possible duplicate delivery and Pending profit on
  missing or inconsistent evidence remain. Existing 21-occurrence counters,
  1000-message outbox, no periodic reports and attribution checks remain in force.
- No operational acceptance, merge, auto-merge or follow-on mission. Owner trial
  and separate explicit merge approval must precede deployment from main.
