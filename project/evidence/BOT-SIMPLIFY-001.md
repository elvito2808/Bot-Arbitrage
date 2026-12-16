# BOT-SIMPLIFY-001

Base `3c455ecba0caf5f18567b9c5a788073a9067dd2d` on main. Work branch `refactor/bot-simplify`. Review scope is offline. No RPC, exchange API, WebSocket, VPS, owner secrets, live signing, real order or production journal was used. The PR head identifies the final commit, including this evidence.

## Contracts

[Official NetSwap source, revision 5422a4d](https://github.com/Netswap/exchange-contracts/blob/5422a4deb405b42827120702999bd41f029d6f6b/contracts/NetSwapRouter.sol) contains the flattened V2 router and interfaces. Source SHA-256 `399b08dcfd55c471c57ba4464965606854856a52425d9b3c858249d0a7eeb1c5`. Compiled with `solcjs --abi` from solc 0.6.12. The arrays were reformatted as JSON. These are source versions, with runtime identity and pool membership subject to startup checks on Andromeda 1088. No live bytecode attestation was performed.

| ABI | Solidity source object | Address or role |
|---|---|---|
| router.json | NetswapRouter | `0x1e876cce41b7b844fde09e38fa1cf00f213bff56` |
| factory.json | INetswapFactory | `0x70f51d68d16e8f9e418441280342bd43ac9dff9f` |
| pair.json | INetswapPair | m.USDT then METIS at `0x3d60afecf67e6ba950b499137a72478b2ca7c5a1` |
| pair.json | INetswapPair | METIS then m.USDC at `0x5ae3ee7fbb3cb28c17e7adc3a6ae605ae2465091` |
| erc20.json | IERC20Netswap | METIS endpoint `0xdeaddeaddeaddeaddeaddeaddeaddeaddead0000`, 18 decimals |
| erc20.json | IERC20Netswap | m.USDT `0xbb06dca3ae6887fabf931640f67cab3e3a16f4dc`, 6 decimals |
| erc20.json | IERC20Netswap | m.USDC `0xea32a96608495e54156ae48931a7c20f0dcc1a21`, 6 decimals |
| oracle.json | OVM_GasPriceOracle, getL1Fee subset | `0x420000000000000000000000000000000000000f` for historical Simulation L1 estimates |

[Metis oracle source](https://github.com/MetisProtocol/mvm/blob/aec14aec8a8d08a19ce731ee273cb55fd9975547/packages/contracts/contracts/L2/predeploys/OVM_GasPriceOracle.sol) revision aec14ae, pragma ^0.8.9, SHA-256 `0d148a95d19feba97953da7feb9c082312baa92ff3ac333ce2a4eb9dea05a404`. The view function accepts bytes and returns uint256. See [deployment evidence](netswap/NETSWAP-IMPL-001.md) and [pair derivations](METIS-DUAL-PAIR-CORR-001.md). The optional owner manifest still pins runtime hashes. No pool discovery or ranking is used.

The Router library at lines 133–149 takes the Factory rate f per thousand. With native reserve N, stable reserve S and exact native amount A, buy costs `S*A*1000 // ((N-A)*(1000-f)) + 1`. Sell returns `A*(1000-f)*S // (N*1000+A*(1000-f))`. The single division and unconditional buy increment matter. Offline tests vary the fee and token order. No Router price calls are needed.

## Execution and risk

Reviewed [Zilliqa main_bot.py](https://github.com/elvito2808/arbitragebot/blob/main/main_bot.py) and [dex_plunderswap.py](https://github.com/elvito2808/arbitragebot/blob/main/dex_plunderswap.py) through GitHub. Retained DEX-first sequencing, local signing, receipt polling and at most two submissions. The owner overrides the old second-attempt multiplier increase. Both estimates use the same configured multiplier (default 2) before the per-transaction L2 cap. No L1 cap is implied.

Startup uses interruptible 1, 2, 4, 8, 16, 32, 60 second waits, repeating at 60. Each valid route checks reserves before initial balance reads. Empty routes lose their cache and have a separate 300 second monitor. Invalid routes are excluded. Both service modes gate admission on the balance timer. Dry-Run now needs KuCoin General read-only credentials in readonly.env to observe real funds. Its simulated inventory remains separate. Normal rechecks the actual requirements and allowance at execution. Balance reads and execution share a lock. Refresh is requested after a complete, partial, failed or unknown outcome, in addition to the 1800 second timer.

A timeout does not establish failure. The default 30 second wait covers finalized transaction evidence. A subsequent plan reads nonce, gas, deadline and reserves again. The same signed identity can be broadcast again. Distinct signed identities for one nonce share a unique nonce claim, with each identity recorded separately in arb_actions. A finalized hash displaces the other only for the same wallet and nonce. For a subsequent nonce the first unresolved claim is tagged RETRY_PENDING. Both transactions could execute. The recovery path never issues a third submission. Unresolved actions retain the shared hold. Two successful DEX executions against one KuCoin order leave an incomplete trade. Operators must review residual exposure. There is no automatic compensation.

The original KuCoin FOK limit is retained while waiting for the DEX. It can fail if the market moves. Only a confirmed DEX success permits one KuCoin submission. A crash or stop before that submission may leave a one-sided position. Recovery only reads durable identities. Unknown P&L stays null. Actual paired results use the fill VWAP, observed exchange fee, both attempts' actual gas when applicable and 1:1 stable parity. No schema migration or history reconstruction was performed.

## Offline evidence

The Linux seccomp runner denies socket creation. The first boot lacked rlp. After installing requirements, 219 of 220 passed because an ignored, obsolete dex/saucerswap/__pycache__ directory tripped the removal test. The orphaned cache was moved outside the checkout. The unmodified base then passed **220/220 in 5.402 s** with `python tools/run_offline_tests.py`. No tracked file or assertion was changed for the baseline. Dependency check `python -m pip check` passed.

Original cases were retained. Policy updates move bytecode and token mutations to validation boundaries, replace the Router disagreement assertion with source arithmetic and call-count checks, require fresh attempts even with cached prices, isolate failed routes and expect zero exchange orders on unconfirmed or failed DEX transactions. The shutdown fixture now reports one-sided execution. Legacy public Simulation tests exercise the common validation and Factory fee path. The historical fee fixture now passes a Web3 contract. Tests also cover unchanged reporting, mode selection, independent venue controls, resource locks, historic journal reopening and simulated-only execution.

Measured with DualPairTests fixtures under deny_sockets, wrapping the shared DualRelay with Mock, threshold 999 USDT, two calls to MissionWorker.assess separated by 11 synthetic seconds and resetting the spy between calls. Both runs returned two snapshots, zero trades. This measures a successful fresh price and evaluation cycle without startup, periodic balance reads or execution. Counts are JSON-RPC methods, independent of HTTP batching. A legacy cache hit could cost less by skipping a price refresh entirely.

| RPC method | Base | Branch |
|---|---:|---:|
| eth_chainId | 2 | 0 |
| eth_getCode | 10 | 0 |
| eth_blockNumber | 2 | 1 |
| eth_getBlockByNumber | 10 | 1 |
| eth_call | 24 | 3 |
| Total | 48 | 5 |

The five calls anchor one block for both routes, read the Factory fee once and fetch each pair's reserves. Per-route price timestamps and expiry are separate.

Synthetic route cycles from test_six_cycles_independent_cache_and_reactivation, using a monotonic fixture clock. KuCoin settlement and DEX retry scenarios run separately.

| Time (s) | m.USDT | m.USDC |
|---|---|---|
| 100 | fresh | fresh, expires at 110 |
| 105 | fresh | transport error, reuse original |
| 109.999 | fresh | reuse original, still expires at 110 |
| 110 | cache valid to 119.999 | error, skip at expiry |
| 111 | independent cache | fresh reserve read succeeds |
| 112 | fresh | zero reserve, cache erased |
| 412 | available | monitor verifies restored reserves and quote succeeds |

## Code and files

Tracked runtime Python files outside tests and tools were enumerated with git ls-files and parsed with Python ast. Physical newline counts include comments and blank lines. ABI JSON, tests and docs are separate. The change removes repeated work while adding explicit lifecycle, retry and reconciliation paths.

| Measure | Base | Branch |
|---|---:|---:|
| Runtime Python files | 39 | 39 |
| Lines | 6779 | 7030 |
| Classes | 90 | 90 |
| Functions including methods and nested definitions | 384 | 389 |

The custom exchange.json was removed in favor of standard per-contract arrays. kucoin/execution_adapter.py moved unchanged to kucoin/execution.py and consumers were updated. The single service entry point metis_service.py remains the systemd target. NetSwap service and normal compose separate paper and signed transports. The adapter maps portfolio requirements and actual amounts, journal owns atomic cross-database nonce claims, and worker/simulation support legacy reporting. Shared execution_model, trade_execution, execution_journal and settlement preserve reservations, history and recovery. network_read bounds transport waits. Paper ledgers, reporting and fee samples remain separate from real settlement. KuCoin orders, REST, signed transport and stream workers preserve exchange-specific behavior. No new runtime Python file was needed.

Final offline suite passed **233/233 in 12.468 s**. All 13 new scenarios in tests/test_bot_simplify.py also passed as a separate group. The tests use fixtures and a synthetic local key. Real endpoint compatibility remains untested by instruction.

### Change inventory

```text
M	.env.example
M	README.md
M	ROADMAP.md
A	dex/netswap/abi/erc20.json
D	dex/netswap/abi/exchange.json
A	dex/netswap/abi/factory.json
A	dex/netswap/abi/oracle.json
A	dex/netswap/abi/pair.json
A	dex/netswap/abi/router.json
M	dex/netswap/adapter.py
M	dex/netswap/cli.py
M	dex/netswap/client.py
M	dex/netswap/config.py
M	dex/netswap/execution.py
M	dex/netswap/journal.py
M	dex/netswap/normal.py
M	dex/netswap/service.py
M	dex/netswap/simulation.py
M	examples/metis-service.json
M	execution_model.py
R100	kucoin/execution_adapter.py	kucoin/execution.py
M	metis_service.py
M	paper_fee_samples.py
A	project/evidence/BOT-SIMPLIFY-001.md
A	tests/test_bot_simplify.py
M	tests/test_cli_normal.py
M	tests/test_execution_adapters.py
M	tests/test_final_integration.py
M	tests/test_metis_dual_pair.py
M	tests/test_metis_service.py
M	tests/test_netswap.py
M	tests/test_normal_pnl.py
M	tests/test_normal_ready.py
M	tests/test_simulation_reporting.py
M	tests/test_trade_execution.py
M	tests/test_worker_coordination.py
M	trade_execution.py
```
