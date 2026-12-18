# FINAL-SETUP-001 r1 — Owner-approved implementation release
Date: 2026-12-18
Authority: Project Agent 0; owner explicitly approved final design, all 15 work packages, 25 acceptance criteria and supplemental decisions.
Checkpoint: CP-FINAL-SETUP-REL-001
Status: RELEASED FOR IMPLEMENTATION ONLY. Merge HOLD.
Repository: elvito2808/Bot-Arbitrage (1486445378)
Branch: feature/telegram-notifications
PR: #19 (retain draft)
Implementation baseline: 4cc92457aa992262e32182fb2ca3e6af9c257929
Main baseline: dddca8a7e7de866aea1071541d191db621dd01fe
Dependency: TELEGRAM-NOTIFY-001 r1, including review corrections and conditional offline review in PR comment 7845023541. Preserve all its approved contracts and documented limitations.
Owner reports VPS cleanup completed within inspected scope; no backup requested. No further VPS changes authorized in this implementation.

## Approved design
Owner decisions Q26=A, Q27=A, Q28=B: prompt once and securely persist credentials; Telegram in both modes; automatic startup after reboot with last selected mode and intended running state. Preserve intentional owner Stop across reboot. First installation never starts trading. Explicit Start required. Normal resumes only under existing safety/reconciliation gates; unresolved transactions follow existing recovery, invalid credentials block trading. Telegram remains independent of trading and SSH.
Provide a clean Ubuntu installer that checks prerequisites, installs Python dependencies and virtual environment, creates dedicated unprivileged accounts and protected configuration/state directories, installs systemd units/socket, fixed authorization rules and initial configuration, verifies installation and opens existing CLI automatically on successful interactive installation. Re-running installer must preserve credentials, settings, journals and state; no destructive reset. No remote installation during development.
Integrate existing CLI rather than rewrite trading engine. Menu: Select Mode, Start, Stop, Restart, Status, Configuration, Balances, Logs, Telegram Settings, Exit. Preserve existing CLI functions. Mode selection alone does not start trading; mode changes require safe stop. On first Normal Start prompt for Metis private key, KuCoin API key/secret/passphrase/UID, Telegram token/chat ID/user ID. Derive public wallet address from key. Validate credentials and connectivity using non-mutating checks; identify invalid inputs and permit correction. Dry-Run prompts only for Telegram credentials, never trading keys; preserve paper balance and simulation configuration facilities. Subsequent starts reuse valid stored credentials. CLI permits credential updates; Telegram cannot. Hide secret input, never log or echo secrets, no command-line secret arguments. Use protected systemd credentials outside checkout, least privilege and atomic updates. Keep /opt/metis-bot, /etc/metis-bot, /etc/metis-telegram, /var/lib/metis-bot, /var/lib/metis-telegram roles. Preserve independent companion and trading service. No trading secret access by Telegram. Telegram failure must not stop trading or delay order execution.
Retain all Telegram notifications, owner-only controls, 21 consecutive-error threshold and recovery, bounded persistent 1000-message queue, attribution safeguards, no periodic reports, no Telegram trading configuration changes. Do not silently claim resolution of known pre-ingestion loss, ambiguous delivery duplicates or Pending profit limitations.
## Work packages
- FS-W01: register mission and use existing authorized branch (no new branch needed)
- FS-W02: inspect and integrate existing CLI and Telegram
- FS-W03: automatic installer
- FS-W04: dependencies and virtual environment
- FS-W05: users and permissions
- FS-W06: complete CLI menu
- FS-W07: Normal credential collection and validation
- FS-W08: Dry-Run input
- FS-W09: Telegram credential management
- FS-W10: secure credential persistence
- FS-W11: unified service control
- FS-W12: reboot policy and durable owner intent
- FS-W13: clean installation and idempotency tests
- FS-W14: integration, regression and security tests
- FS-W15: final documentation, evidence and existing PR handoff
## Acceptance criteria (initially pending)
- FS-AC01: clean Ubuntu installation
- FS-AC02: automatic dependency installation
- FS-AC03: automatic users and directories
- FS-AC04: automatic systemd installation
- FS-AC05: CLI opens after successful installation
- FS-AC06: no trading start during installation
- FS-AC07: independent Dry-Run/Normal selection
- FS-AC08: Normal first Start collects trading credentials
- FS-AC09: Dry-Run never requests trading credentials
- FS-AC10: Telegram credentials collected in both modes
- FS-AC11: secret input hidden
- FS-AC12: secure credential persistence
- FS-AC13: invalid inputs correctable
- FS-AC14: valid stored credentials reused
- FS-AC15: independent of SSH
- FS-AC16: CLI Start/Stop/Restart
- FS-AC17: Telegram Start/Stop/Restart
- FS-AC18: reboot respects last mode and durable owner running/stopped intent
- FS-AC19: preserve journals and prevent duplicate trades
- FS-AC20: reinstall preserves data
- FS-AC21: preserve approved Telegram capabilities
- FS-AC22: no changes to trading algorithm or execution policy
- FS-AC23: no secret disclosure
- FS-AC24: all prior and new offline tests pass
- FS-AC25: complete final installation and operation documentation
## Execution and delivery
Implement as one integrated mission on existing branch and PR. Preserve trading algorithm, execution policy, profit calculation, fees, volumes, thresholds and existing safeguards. Do not modify main, merge, enable auto-merge, delete branches, perform live orders/signing/approvals/transfers, use real credentials, or change VPS. Test with network sockets blocked; mock systemd, credential checks and external calls where necessary. Run all 266 reported baseline tests plus new tests; report actual results, not assumed counts. Distinguish mocked/offline installer evidence from actual Ubuntu/systemd/polkit/Telegram operational verification. Publish evidence at project/evidence/FINAL-SETUP-001.md with exact SHAs, all 15 work packages, 25 criteria, regression counts, changed files, limitations and exact owner clean-install/Dry-Run instructions. Update PR description to current evidence and retain draft. Verify remote head. Owner operational trial of reviewed branch precedes separate explicit merge approval; final main deployment follows merge. Do not claim operational acceptance or zero risk. No further mission starts automatically.
