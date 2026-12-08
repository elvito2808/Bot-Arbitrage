# ARB-EXEC-CORR-001 — Stage 8 offline correction

Date 2026-12-08. Repository `elvito2808/Bot-Arbitrage`, branch `main`.
Owner decision 86 A. Review baseline `909ea34a028b82f32d2dd03418929202ac3a1be5`.
Authorized release CP-ARB-EXEC-CORR-REL-001, SHA `bcfbc5ce58f7cb2405c32ab35c7af2fff0340af3`.
Implementation SHA `a20f8ddc88b2f45620c209bd98141e0faba223f2`.

**Project Agent 0 handoff.** Review this delivery and its implementation commit against the corrective release. Re-run the blocked-socket suite and inspect the attribution contract, nonce linkage, and exact-versus-bounded fee accounting. Independent review and owner acceptance are pending. [Correction mission](../../missions/ARB-EXEC-CORR-001.md) · [Independent findings](ARB-EXEC-REVIEW-001.md)

## Verification

```sh
PYTHONPATH=. python tools/run_offline_tests.py
python -m pip check
git diff --check bcfbc5ce58f7cb2405c32ab35c7af2fff0340af3 HEAD
```

- Authorized release before edits: **140/140** tests passed.
- Corrected delivery: **153/153** tests passed, including all **140 baseline scenarios** and **13 new tests**. Linux seccomp denied `socket` and `socketpair` before discovery, with existing EPERM assertions preserved. Dependency consistency and whitespace checks passed.
- No baseline assertions were removed or weakened. The Stage 8 trade fixtures now simulate principal, fee, and hold movements with source cursors instead of holding balances constant. The adapter integration fixture now provides matching synthetic ledger activity and independent valuation evidence. The legacy NetSwap fixture wraps its existing nonce source in block-bound confirmed/pending evidence, preserving the nonce replay scenario. Existing simulated signature assertions still use synthetic keys.
- No live connectivity or VPS checks, real signing, orders, approvals, transactions, or asset transfers were performed. GitHub source access and publication were separate from the test runner.

## Corrective criteria

| Finding | Correction and evidence |
|---|---|
| B01 | The opening resource observation and each pre-dispatch available/held checkpoint are persisted with the trade or action. The complete source window must reproduce the ordered checkpoints and final observation. Every trade movement is checked against the canonical action identity and actual signed resource deltas from receipt/fill reconciliation, including credits and fee debits. External movements carry independent references, and trade holds and protected floors must reconcile. Synthetic positive tests use changing balances across all four directions and overlapping trades crediting shared USDT. Fresh inconsistent balances, stale/incomplete observations, missing attribution, and residual holds leave protection intact. |
| R02 | Integrated and legacy writers use the same existing Metis wallet/nonce namespace on chain 1088. Both require matching confirmed and pending nonce evidence pinned to the quote block. The claim binds canonical wallet, nonce, chain, signed hash and intent fingerprint. Integrated claim and cross-venue intent commit together; the terminal venue record and actual also commit together. Tests cover different hashes attempting the same pending or terminal nonce across writers and restart, a proven next nonce, and claim rollback when intent insertion fails. |
| R03 | Native fee asset and quantity are persisted apart from rate bound, source, observation time, expiry, and quality. Reserve-ratio conversions no longer authorize these execution plans. Independent bounds support risk calculations while exact realized P&L stays unset without exact conversion evidence. Quote or base fees already included in actual cash or net volume are counted once. Tests cover unavailable independent valuation, bounded-only settlement, and separate KCS fee attribution. Strict entry, the frozen 0.15 default loss bound and retry limits remain covered. |
| R04 | Added cases cover inconsistent balances, missing attribution across restart, shared and external movements, trade-specific unresolved holds, failed prerequisites, stale and incomplete history, nonce collision/rollback, absent or ambiguous valuation/nonce evidence, and the crash after durable attributed disposition before hold release. Retained baseline scenarios cover all four directions, failed first legs, crash before/after send and receipt, retry/exposure quarantine, stale snapshots, and Normal denial. |

## Work packages

| Package | Evidence |
|---|---|
| W01 | Verified checkpoint and reviewed mission, roadmap, Stage 8 delivery, independent finding and affected source/test bodies. Ran the 140-test baseline before edits. |
| W02 | `settlement.py`, `execution_journal.py` and `trade_execution.py` implement and verify the B01 contract. A no-send abort requires no persisted action. A failed first leg or prerequisite requires attributed actual costs before terminal disposition. Disposition is durable before release, with in-flight observations invalidated under the admission lock. |
| W03 | `dex/netswap/execution.py`, `dex_execution.py` and `execution_journal.py` enforce R02. SQLite uses existing on-disk rollback journals with full synchronization for atomic links across files. Nonconforming journal modes fail closed. |
| W04 | `execution_model.py`, `dex_execution.py` and `kucoin/execution_adapter.py` separate actual cash, units and valuation and implement R03. Bounded costs still constrain an otherwise eligible completion. |
| W05 | `test_trade_execution.py` and `test_execution_adapters.py` add the R04 cases. The fixture support is synthetic and the original fixture scenarios are preserved. |
| W06 | Updated Persian README, roadmap and this review handoff. Publication is a fast-forward to `main`. |

## Limitations

- The settlement contract requires an independently vetted source capable of complete canonical movement history, consistent cursors, and explicit action/external attribution. It cannot establish those properties using current read-only balance endpoints alone. No live settlement or valuation provider is shipped or authorized. Legacy unlinked history and old terminal rows without a disposition fail closed. The schema migration preserves historical rows and requires review of their former conclusions rather than treating them as attributed settlements.
- Local process fencing and the shared existing journal guard cooperating writers that use the same canonical journal. Multi-host, separate-filesystem and external wallet/account activity still require independent ownership evidence. No new reservation database was added.
- Restart performs lookup only for durable identities. Unresolved exposure remains quarantined and has no realized P&L. Prior deployment, account eligibility, comprehensive fee, nonce, canonical receipt, KuCoin pagination/settlement and owner-only VPS gates remain open. Normal remains disabled.

## Changed paths

- `dex/netswap/execution.py`, `dex_execution.py`, `execution_journal.py`, `execution_model.py`, `kucoin/execution_adapter.py`, `settlement.py`, `trade_execution.py`
- `tests/settlement_fixture.py`, `tests/test_execution_adapters.py`, `tests/test_netswap.py`, `tests/test_trade_execution.py`
- `README.md`, `ROADMAP.md`, `project/evidence/execution/ARB-EXEC-CORR-001.md`
