# TELEGRAM-NOTIFY-001 r1 — Owner-approved implementation release

Date: 2026-12-18
Authority: Project Agent 0; owner explicitly approved final design, all 15 work packages, 24 acceptance criteria and supplemental decisions.
Status: RELEASED FOR IMPLEMENTATION ONLY. Merge HOLD pending separate owner acceptance.
Repository: elvito2808/Bot-Arbitrage (1486445378)
Baseline: dddca8a7e7de866aea1071541d191db621dd01fe
Branch: feature/telegram-notifications

## Approved contract
Independent metis-telegram.service alongside metis-bot.service, automatic startup, separate unprivileged user, outbound long polling, no new inbound port. English messages, private owner chat only, authenticate both numeric user and chat IDs. Both Dry-Run and Normal clearly labeled. No periodic reports. Telegram failure must not stop trading or delay order execution. No access to trading secrets. Token only in protected VPS credentials, never repository or logs.
All profitable opportunities including unfunded ones, with direction, amount, estimated profit, execution eligibility/reason. No trade-start message. Report each final successful, failed, incomplete or unknown outcome; Pending report and subsequent completion when evidence becomes valid. Trade outcomes are independent of error alert threshold. Notify service start, stop and restart result.
Required final report fields: mode, status, arbitrage (pair), metis_kucoin, usdt_kucoin, metis_netswap, m.USDT_netswap, m.USDC_netswap, metis_price, total_usdt, total_metis, diff_metis, diff_usdt, profit. Totals sum the three stablecoins at 1:1 and both METIS balances respectively. Diffs are after minus immediately before the same trade. Profit = diff_usdt + diff_metis * KuCoin reference METIS price at trade completion. Use attributed valid balances; no double counting fees; unrelated transfers, missing price or uncertain attribution => Pending/Unknown, never fabricated realized profit. Dry-Run uses paper balances.
Independent persistent error counters per normalized error identity; consecutive failures only; alert at 21,42,63,... for ALL errors including critical. Reset on verified recovery and send Recovery only if previously alerted. Existing protective actions remain immediate and independent.
Persistent bounded queue max 1000 messages; priority: trade results/resolutions, eligible critical alerts, command responses/service status, ordinary alerts/recovery, opportunities. Evict lower priority first, log every drop locally, preserve original event time, retry with backoff and Telegram rate limits, stable event IDs; ambiguous delivery can duplicate. Never delete trading journals.
Commands and menu: /start (menu), /status, /start_bot, /stop_bot, /restart_bot, /balance, /profit, /last_trade, /logs, /trade_logs, /error_logs, /errors, /config, /help. Logs default 20 lines max 100, redact secrets. Profit/status/config read-only and distinguish modes. Service actions require owner confirmation expiring after 60 seconds; reject stale/replayed/duplicate commands. Only fixed allowlisted service operations on metis-bot.service, no arbitrary shell, no root Telegram process. Start uses existing configuration. Stop/restart prevent new trades and safely settle/reconcile active work under existing safeguards; no forced mid-trade stop, duplicate orders, bypass of recovery or journal reset. If safe stop cannot be established, report blocked rather than claim success. Telegram stays available while trading service stopped. No changes to trading parameters, mode, RPC, withdrawals, transfers or secret access.
Owner clarification supersedes Q24 read-only choice solely for fixed service control. All other restrictions remain.

## Work packages
- TG-W01: mission registration and branch
- TG-W02: Telegram Bot API transport
- TG-W03: owner authentication and authorization
- TG-W04: persistent bounded queue
- TG-W05: opportunity events
- TG-W06: trade outcome events
- TG-W07: attributed balance and profit reporting
- TG-W08: persistent error counters and recovery
- TG-W09: read-only commands and menu
- TG-W10: safe service control
- TG-W11: log access and secret redaction
- TG-W12: independent systemd service
- TG-W13: offline and security tests
- TG-W14: VPS install/update/configuration instructions
- TG-W15: delivery review and PR

## Acceptance criteria (all initially pending)
- TG-AC01: all profitable opportunities reported
- TG-AC02: unfunded opportunities reported
- TG-AC03: no trade-start notification
- TG-AC04: successful, failed and incomplete outcomes reported
- TG-AC05: unknown outcomes reported and resolved
- TG-AC06: owner profit formula correct
- TG-AC07: no definitive profit on invalid evidence
- TG-AC08: Dry-Run and Normal isolated and labeled
- TG-AC09: independent consecutive error counts
- TG-AC10: alerts at multiples of 21
- TG-AC11: recovery notification
- TG-AC12: no periodic status reports
- TG-AC13: persistent queue bounded at 1000
- TG-AC14: trading continues during Telegram outage
- TG-AC15: unauthorized commands rejected
- TG-AC16: correct safe start/stop/restart
- TG-AC17: Telegram available while trading stopped
- TG-AC18: no duplicate trades on restart
- TG-AC19: status, balances, profit and logs available
- TG-AC20: trading configuration immutable via Telegram
- TG-AC21: no secret disclosure
- TG-AC22: stale/replayed control commands rejected
- TG-AC23: all baseline and new offline tests pass
- TG-AC24: complete installation and usage documentation

## Execution and handoff
Implement all packages as one mission in the authorized branch. Inspect existing service lifecycle, journals and balance attribution before integration; preserve trading algorithm, execution policy, fees, volumes, thresholds and existing protective controls. Do not remove unrelated branches or files. Run baseline and new tests offline with sockets blocked, including failure, restart, replay, authorization and redaction cases. No live orders, signing, transfers, approvals, VPS changes or real Telegram credentials during implementation. Document any blocker or unmet criterion honestly. Publish implementation and evidence commits, verify remote SHA, open PR against main, report exact SHA, test counts, criterion matrix, changed files, limitations and owner VPS procedure to Agent 0. No merge or auto-merge until separate owner approval. Live Telegram Dry-Run verification and final operational acceptance remain later owner steps.
