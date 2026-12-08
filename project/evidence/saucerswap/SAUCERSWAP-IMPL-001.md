# SAUCERSWAP-IMPL-001 delivery report

## Scope and Git evidence

| Item | Value |
|---|---|
| Repository and target | `elvito2808/Bot-Arbitrage`, `main` |
| Authorization checkpoint | `99129d63fe56aca7088a71543f989722a8e23201` |
| Verified implementation baseline | `99129d63fe56aca7088a71543f989722a8e23201` |
| Final implementation commit | `0ecab9fbcb3375c2cdec11796540782f58083851` |
| Evidence commit | The subsequent commit containing this report |
| Delivery scope | Read-only VPS diagnostics and offline-verified transaction building blocks |

The baseline contained the README and roadmap. There were no existing shared interfaces or regression tests to run. The adapter exposes connection, balances, liquidity, quotes, unsigned swap preparation and price diagnostics. Integrating a shared opportunity engine, Worker scheduler and manual RELOAD command is pending.

Changed files include `dex/__init__.py`, `dex/saucerswap/{__init__,config,rpc,client,wallet,native,execution}.py`, `dex/saucerswap/abi/v1.json`, `logging_utils.py`, `tools/{check_saucerswap,run_offline_tests}.py`, `tests/test_saucerswap.py`, `requirements.txt`, `.env.example`, `.gitignore`, `README.md`, `ROADMAP.md`, and this report.

## Technical evidence reviewed on 2026-12-08

| Item | Evidence and result |
|---|---|
| Hedera Mainnet and units | Chain ID 295 is the mainnet configuration. The relay source defines 10¹⁰ weibars per tinybar and converts native relay balances to weibars. SDK payable amount uses tinybars. Offline fixtures verify both directions of conversion. |
| SaucerSwap deployment | Official deployment list identifies V1 Factory `0.0.1062784`, RouterV3 `0.0.3045981`, and the WHBAR HTS token `0.0.1456986`. The client encodes numeric IDs as Hedera long-zero addresses. VPS resolution and deployed-code identity are outstanding. |
| USDC and fixed pool | Official quickstart identifies USDC `0.0.456858` with six decimals. Official farm weights link HBAR/USDC V1 to `0.0.1462797`. The client checks eight WHBAR decimals, six USDC decimals, pair tokens in either order, and both Router/pair factory bindings at a consistent block. These runtime checks were exercised with fixtures. The EVM alias in the old repository remains a candidate pending independent explorer verification. |
| ABI | The ABI is a curated subset of official core interfaces and Router examples. The source documents exact-output HBAR buys and exact-input HBAR sales. Offline tests verify selectors, calldata and decoding. The verified explorer route was blocked by the cloud proxy, so deployed bytecode compatibility remains open. |
| HTS prerequisites | Router docs describe native wrapping and the input-token allowance. SDK transaction bodies show an exact, bounded USDC allowance for the Router and USDC-only association. No direct WHBAR allowance is constructed. Current account association and token-specific custom fee schedules remain unverified. |
| Keys and fees | Hiero Python SDK 0.3.0 accepts both key types. Matching both interpretations of a raw 32-byte export against the independently obtained ledger public key avoids guessing the type. The SDK serializes the maximum transaction fee in tinybars. Relay gas estimation and USDC valuation are diagnostic. Complete native ContractExecute and prerequisite fee coverage, including HTS custom fees, is pending. |
| Reference projects | Reviewed the fixed-route pricing and cost coverage in Arbitrage-multi-Dex at `8846d88be7e3c5993dbd77eb23346935218b04db`. Reviewed actual formatting, handlers and error reporting in Zilliqa `main_bot.py` and `logging_utils.py` at `261789ebba51694b783dd17710805528d9275019`. Both checkouts were read-only references. |

Pinned sources and ABI references.

- SaucerSwap documentation and deployment list, source revision `eb1bf03b3cd323c5d2d2293959a748c18d04fa5a`. [Contracts](https://github.com/saucerswaplabs/docs/blob/eb1bf03b3cd323c5d2d2293959a748c18d04fa5a/developers/contracts.mdx) · [USDC](https://github.com/saucerswaplabs/docs/blob/eb1bf03b3cd323c5d2d2293959a748c18d04fa5a/developers/quickstart.mdx) · [V1 pool](https://github.com/saucerswaplabs/docs/blob/eb1bf03b3cd323c5d2d2293959a748c18d04fa5a/protocol/saucerswap-v1/farm-weights.mdx)
- Router interface and implementation excerpts. [Quotes](https://github.com/saucerswaplabs/docs/blob/eb1bf03b3cd323c5d2d2293959a748c18d04fa5a/developers/v1/swap/swap-quote.mdx) · [HBAR buy](https://github.com/saucerswaplabs/docs/blob/eb1bf03b3cd323c5d2d2293959a748c18d04fa5a/developers/v1/swap/swap-tokens-for-hbar.mdx) · [HBAR sell](https://github.com/saucerswaplabs/docs/blob/eb1bf03b3cd323c5d2d2293959a748c18d04fa5a/developers/v1/swap/swap-hbar-for-tokens.mdx)
- SaucerSwap core source, revision `873d092321ac4872e16f5eb702cef770f9cd790f`. [Factory interface](https://github.com/saucerswaplabs/saucerswaplabs-core/blob/873d092321ac4872e16f5eb702cef770f9cd790f/contracts/interfaces/IUniswapV2Factory.sol) · [Pair interface](https://github.com/saucerswaplabs/saucerswaplabs-core/blob/873d092321ac4872e16f5eb702cef770f9cd790f/contracts/interfaces/IUniswapV2Pair.sol) · [Token interface](https://github.com/saucerswaplabs/saucerswaplabs-core/blob/873d092321ac4872e16f5eb702cef770f9cd790f/contracts/interfaces/IERC20.sol)
- Hiero relay and installed SDK release. [Relay constants](https://github.com/hiero-ledger/hiero-json-rpc-relay/blob/5f04254af578b4e1fb4392b297290a5c36f5950d/src/relay/lib/constants.ts) · [Python SDK 0.3.0](https://pypi.org/project/hiero-sdk-python/0.3.0/)
- Zilliqa reference. [Backend loop and log handlers](https://github.com/elvito2808/arbitragebot/blob/261789ebba51694b783dd17710805528d9275019/main_bot.py) · [Logging and error reporting](https://github.com/elvito2808/arbitragebot/blob/261789ebba51694b783dd17710805528d9275019/logging_utils.py)

Python 3.12.14 was used. Direct dependencies are `hiero-sdk-python==0.3.0`, `eth-abi==5.2.0`, `pycryptodome==3.24.1`, and `python-dotenv==1.2.4`.

## Owner decision compliance

| Decisions | Verified implementation | Outstanding |
|---|---|---|
| 17–18 | Fixed pool selection, chain and identity checks, exact HBAR volume in both Router calls | Deployment-bound EVM alias and live Router responses |
| 19–20 | Deterministic raw and DER key matching for both algorithms using synthetic keys | Owner account-key lookup and authorized signing integration |
| 21–22, 27 | Bounded USDC-only approval and association preflight, unsigned SDK messages | Current ledger association status, prerequisite fee queries and execution |
| 23–24, 28 | 1 basis point limits and independent 30-second Router deadline | Provider acceptance |
| 25–26, 29 | Fail-closed preflight for missing or excessive native fee evidence, SDK maximum fee field and reserve bounds | Native fee provider and effective ledger charge semantics |
| 30 | Exact-volume buy and sell, reserve-derived cost valuation and no second pool fee deduction | Verified HTS fee schedule, all-in cost and shared opportunity wiring |
| 31 | Durable transaction identity guard and deadline delegated to receipt lookup. SUCCESS, FAILED and UNKNOWN are tested against synthetic receipts | Native submission, authoritative receipts and actual movement/fee reconciliation |
| 32 | HBAR log files, general midnight UTC rotation with seven backups, reference error/trade handler settings and configurable DEBUG | Live key-type, transaction and cycle records from a running Worker |
| Worker settings | Approved initial amounts, caps and intervals in validated settings | Runtime scheduling, balance refresh and manual RELOAD wiring |

## Offline test evidence and live scope

`/tmp/mission-venv/bin/python -m tools.run_offline_tests` discovered and passed **17 tests** on the implementation commit. The runner installed a Linux seccomp filter before discovery, and the suite asserted that creating a socket returned `EPERM`. Fixtures cover the read-only workflow and malformed state, native message construction, key handling, bounded exposure and unresolved receipt behavior. `pip check` passed. There was no preexisting suite.

No live operational endpoint was called. The executable diagnostic's RPC transport only allows chain, block, balance, contract reads and gas estimation. It receives a public address and has no signer or submission client. No real approval, association, signing, order, asset transfer or broadcast took place.

## Owner VPS verification

1. From the repository root, create a Python 3.12 virtual environment and install the pinned direct dependencies. On Linux, ensure `libseccomp.so.2` is available for tests.

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   .venv/bin/python -m tools.run_offline_tests
   ```

2. Copy `.env.example` to `.env`. Set `HEDERA_RPC_URL` to the owner's HTTPS Hedera Mainnet relay and `HEDERA_ACCOUNT_ADDRESS` to the public wallet EVM address. Check the public wallet mapping in HashScan or HashPack independently. The diagnostic requires only public addresses and the configured relay endpoint.
3. Run this command on the VPS.

   ```sh
   .venv/bin/python -m tools.check_saucerswap --debug
   ```

4. If the Factory returns an alias for the pair, verify the alias maps to contract `0.0.1462797` using verified explorer metadata, then rerun with `--verified-pool-alias <verified-address>`. For a mismatch, preserve the error and verify the binding before continuing.
5. Check mainnet chain ID 295, RouterV3 and Factory identifiers, WHBAR/USDC decimals, balances, reserve amounts and both exact 10,000 HBAR quote amounts in the console and `logs/HBAR/arbitrage_bot.log`. See `logs/HBAR/errors.log` for incomplete reads or relay gas estimates. `logs/HBAR/trades.log` is created and should remain empty during this diagnostic.
6. Review the separate gas estimate for each direction. Insufficient balance, allowance or association can prevent relay simulation. Record the failure without changing any ledger state. A successful relay estimate is provisional. Corroborate full native and HTS costs independently before enabling any execution path.

## Delivery status

Offline verification passed for the delivered diagnostics and transaction-building components. The cloud proxy refused the deployed-contract explorer and direct documentation access with HTTP 403. Official GitHub source was used for the source-level review. VPS verification, deployed bytecode/alias corroboration, HTS custom-fee evidence, native fee coverage and a full Worker integration remain open. There is no live submission adapter in this delivery.
