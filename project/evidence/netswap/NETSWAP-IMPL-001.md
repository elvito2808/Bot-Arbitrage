# NETSWAP-IMPL-001 delivery evidence

| Item | Result |
| --- | --- |
| Repository and branch | `elvito2808/Bot-Arbitrage`, `main` |
| Authorized checkout checkpoint | `11ca485c2089b6cf93e92a7b9ef6a6c6d79e07f1` |
| Design baseline named in the mission | `33ecd16f6aea7e902cc040c44e0c8f34f1e42ef0` |
| Implementation revision | `a8c05efd705ec4e81fdba6f11a2d7e5c64b7ab2c` |
| Evidence revision | The subsequent commit containing this report |
| Result | Offline NetSwap adapter and Simulation verified. Production deployment remains blocked. |

## Technical evidence reviewed on 2026-12-08

| Item | Finding |
| --- | --- |
| Chain and published addresses | NetSwap's official repository lists Andromeda 1088, Router `0x1e876cce41b7b844fde09e38fa1cf00f213bff56`, Factory `0x70f51d68d16e8f9e418441280342bd43ac9dff9f`. Metis client source also defines chain 1088. |
| Native METIS and WMETIS | Official Router source identifies a `Metis()` endpoint. Deployment script passes `0xdeaddeaddeaddeaddeaddeaddeaddeaddead0000`, also identified as OVM ETH in the Metis implementation. The published Router spends `msg.value` for native sells and pays the recipient with a native value call for buys. The route uses the native predeploy, not a separately deposited wrapper, and checks the Router getter at the quote block. |
| Stablecoin and pair | Official bridge token list identifies m.USDT as `0xbb06dca3ae6887fabf931640f67cab3e3a16f4dc`. Expected scales are 18 native and 6 stable, both checked through token calls. The previous project's candidate pair `0x3d60afecf67e6ba950b499137a72478b2ca7c5a1` is unverified and is never selected by default. |
| ABI and price math | Published source uses `swapTokensForExactMetis(uint256,uint256,address[],address,uint256)` for exact-output native buys and payable `swapExactMetisForTokens(uint256,address[],address,uint256)` for exact-input native sells. The read methods are `getAmountsIn(uint256,address[])` and `getAmountsOut(uint256,address[])`. Both return `uint256[]`. Factory fee is `feeRate()` per 1000, read at the same block as token ordering and reserves. With METIS reserves `B`, stable reserves `S`, amount `A` and multiplier `M=1000-feeRate`, buy is `floor(S*A*1000/((B-A)*M))+1`, sell is `floor(A*M*S/(B*1000+A*M))`. Router totals must match. |
| Network fee semantics | Metis source shows separate post-Shanghai sequencer L1 charges beyond L2 gas. The rollup fee source derives L1 costs from encoded transaction data and oracle inputs. `eth_estimateGas` alone supplies neither the total fee nor a hard L1 ceiling. The injected planner accepts a bound only for the matching intent, nonce and block and caps the sum for each transaction. The shipped deployment has no provider that proves this bound. |
| Deployment status | Direct HTTP document retrieval of the NetSwap and Metis documentation sites and explorer Router/pair contract pages hit proxy CONNECT HTTP 403. The official GitHub manuals, source and bridge records were available. Mainnet verified explorer ABI, source/bytecode matching, pair identity and current token behavior remain outstanding. The bundled ABI is a curated published source interface. |

Pinned references:

- Official NetSwap contracts revision `5422a4deb405b42827120702999bd41f029d6f6b`. [Deployment list](https://github.com/Netswap/exchange-contracts/blob/5422a4deb405b42827120702999bd41f029d6f6b/README.md) · [Router](https://github.com/Netswap/exchange-contracts/blob/5422a4deb405b42827120702999bd41f029d6f6b/contracts/NetSwapRouter.sol) · [Factory](https://github.com/Netswap/exchange-contracts/blob/5422a4deb405b42827120702999bd41f029d6f6b/contracts/NetswapFactory.sol) · [Deploy script](https://github.com/Netswap/exchange-contracts/blob/5422a4deb405b42827120702999bd41f029d6f6b/scripts/deploy.js)
- Metis MVM revision `2957009629982ef605cbbc2b21bf9960ed4c1c2f`. [Chain configuration](https://github.com/MetisProtocol/mvm/blob/2957009629982ef605cbbc2b21bf9960ed4c1c2f/l2geth/params/config.go) · [Native predeploy](https://github.com/MetisProtocol/mvm/blob/2957009629982ef605cbbc2b21bf9960ed4c1c2f/l2geth/rollup/dump/constants.go) · [State transition](https://github.com/MetisProtocol/mvm/blob/2957009629982ef605cbbc2b21bf9960ed4c1c2f/l2geth/core/state_transition.go) · [L1 rollup fees](https://github.com/MetisProtocol/mvm/blob/2957009629982ef605cbbc2b21bf9960ed4c1c2f/l2geth/rollup/fees/rollup_fee.go) · [Bridge token list](https://github.com/MetisProtocol/metis-bridge-resources/blob/98a1bba0589f9b64cca1a82fd9804aeba793ee92/metis-l2-token-list.json)
- Attempted documentary downloads. [NetSwap docs](https://docs.netswap.io/) · [Metis docs](https://docs.metis.io/) · [Router explorer](https://andromeda-explorer.metis.io/address/0x1e876cce41b7b844fde09e38fa1cf00f213bff56?tab=contract) · [Pair candidate explorer](https://andromeda-explorer.metis.io/address/0x3d60afecf67e6ba950b499137a72478b2ca7c5a1?tab=contract)
- Read-only reference review. Arbitrage-multi-Dex `8846d88be7e3c5993dbd77eb23346935218b04db`, fixed-route, ABI, fee and settlement code. Zilliqa `261789ebba51694b783dd17710805528d9275019`, rotation and per-file logging. [DEX service](https://github.com/elvito2808/Arbitrage-multi-Dex/blob/8846d88be7e3c5993dbd77eb23346935218b04db/arb_dex/service.py) · [Zilliqa main](https://github.com/elvito2808/arbitragebot/blob/261789ebba51694b783dd17710805528d9275019/main_bot.py) · [Zilliqa logging](https://github.com/elvito2808/arbitragebot/blob/261789ebba51694b783dd17710805528d9275019/logging_utils.py)

## Implementation and decisions

- **33–34.** `dex/netswap/{config,client,execution}.py` and `abi/exchange.json` implement code hash, canonical block, chain, pair, decimal, reserve and ABI checks, exact direct 50-METIS quotes, and offline EIP-155 ECDSA packet signing. Signing checks the derived public wallet. Hash, nonce and intent are stored before injected submission. Receipt hash, sender, target, nonce, canonical status and fee are checked. UNKNOWN retains the reservation and blocks sending across restarts. The operator process cannot enable Normal.
- **35–39.** Bounded 5000 m.USDT allowance, 0.01% slippage, 30-second transaction deadline and receipt timeout, 0.01 METIS per-transaction fee cap, and 1 METIS reserve. Requote and recheck profit after a confirmed approval. Convert bounded fees once at the pool reserve ratio. Router totals already include pool fees. The stablecoin comparison uses 1:1, separate opposing venue fees, and a profit strictly above 0.15 USDT.
- `dex/netswap/worker.py`, `main_bot.py`, `workers.py` and `logging_utils.py` implement independent HBAR and METIS Simulation cycles, 10-second check intervals, 5-second read freshness, 300-second balance refresh, manual reload and three-file logging. Simulation uses read-only availability and fee observation methods. It never reserves, signs or submits. Runtime settings are amount, threshold, interval, enabled state, log level and Simulation mode. RPC, wallet, evidence and keys are restart-only. No KuCoin adapter exists.
- `tools/check_netswap.py`, `.env.example`, `README.md`, `ROADMAP.md`, `tests/test_netswap.py` and `requirements.txt` supply the owner-only diagnostic, documentation and tests. The only new direct dependency is `eth-account==0.13.7` for packet signing. Tests ran with Python 3.12.14 and the existing dependencies, including eth-abi 5.2.0 and PyCryptodome 3.24.1.

## Test evidence

The baseline command `/tmp/mission-venv/bin/python -m tools.run_offline_tests` passed **34/34** SaucerSwap tests. New coverage was run with socket creation denied before discovery:

```sh
/tmp/mission-venv/bin/python - <<'PY'
import unittest
from tools.run_offline_tests import deny_sockets

deny_sockets()
suite = unittest.defaultTestLoader.discover("tests", pattern="test_netswap.py")
assert suite.countTestCases() == 11
raise SystemExit(not unittest.TextTestRunner().run(suite).wasSuccessful())
PY
/tmp/mission-venv/bin/python -m tools.run_offline_tests
/tmp/mission-venv/bin/python -m pip --disable-pip-version-check check
```

**11/11 NetSwap tests and 45/45 full-suite tests passed.** The first full run exposed an HBAR-specific market quote field in the new METIS integration. The Worker now obtains the market quote through a narrow adapter method, preserving the existing HBAR path. The rerun covered both directions, rounding, reserve and fee coverage, code mismatches, stale quotes, synthetic signature recovery, confirmed approval refresh, journaled UNKNOWN, restart and nonce reuse, Simulation, RELOAD, and Worker isolation. The dependency check passed.

No operational network, VPS, real signing or broadcast tests were performed. No asset was transferred. Normal remains disabled.

## Owner VPS procedure, deferred until all development stages finish

1. Independently retrieve verified mainnet Router, Factory, candidate pair, native endpoint and m.USDT source and runtime. Check that the exact source-level ABI above matches the deployment. Bind the pair address through the reviewed Factory and Router route and verify code, token order and decimals. Where a proxy is involved, verify the implementation as well.
2. Set `METIS_DEPLOYMENT_FILE` to an owner-reviewed JSON document with `pair` and five Keccak-256 runtime hashes under `router_hash`, `factory_hash`, `pair_hash`, `metis_hash` and `stable_hash`. Set `METIS_RPC_URL` and `METIS_ACCOUNT_ADDRESS` to the owner's HTTPS Andromeda relay and public wallet. This diagnostic needs no private key. Use verified deployment values only.
3. Follow the dependency and offline test commands in the README. Then run the read-only diagnostic on the VPS:

   ```sh
   .venv/bin/python -m tools.check_netswap
   ```

   Review `logs/METIS/arbitrage_bot.log` and `logs/METIS/errors.log` for chain ID, matched runtime hashes, route, balances, reserve-derived quotes, and L2 gas estimates. Insufficient allowance can prevent a buy estimate. Leave the wallet unchanged. The diagnostic estimates L2 gas separately and cannot establish a full transaction fee cap.
4. Production integration still requires a provider that establishes bounded L1 and L2 fees for the exact transaction, a canonical receipt/nonce observation provider, shared reservation and opposing market providers, and separate owner authorization for Normal. Keep Normal disabled while any gate remains open.
