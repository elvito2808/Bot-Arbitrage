# SAUCERSWAP-CORR-001 delivery evidence

| Item | Result |
| --- | --- |
| Repository | `elvito2808/Bot-Arbitrage`, `main` |
| Owner authorization | `99129d63fe56aca7088a71543f989722a8e23201` |
| Original handoff | `589ecf7b8e07101c89adbba2bb98dcc88cac6ffd` |
| Correction checkout baseline | `3296f82210ed50360e664cee23048edeed1cec0d` |
| Correction implementation | `70e1a04d4512f6bff498ac639e0992db57c5b93e` |
| Evidence revision | The subsequent commit containing this report |
| Result | Offline execution and Worker paths verified. Production deployment remains blocked. |

## Independent source review and deployment evidence

The official SaucerSwap documentation repository at `eb1bf03b3cd323c5d2d2293959a748c18d04fa5a` supplies the mainnet RouterV3 `0.0.3045981`, Factory `0.0.1062784`, WHBAR `0.0.1456986`, USDC `0.0.456858`, and V1 pool reference `0.0.1462797`. The two directional quote and swap signatures agree with the Solidity examples. Factory, pair, ERC-20 and reserve result widths agree with the core interfaces at `873d092321ac4872e16f5eb702cef770f9cd790f`. [Contracts](https://github.com/saucerswaplabs/docs/blob/eb1bf03b3cd323c5d2d2293959a748c18d04fa5a/developers/contracts.mdx) · [Quote](https://github.com/saucerswaplabs/docs/blob/eb1bf03b3cd323c5d2d2293959a748c18d04fa5a/developers/v1/swap/swap-quote.mdx) · [Pool](https://github.com/saucerswaplabs/docs/blob/eb1bf03b3cd323c5d2d2293959a748c18d04fa5a/protocol/saucerswap-v1/farm-weights.mdx) · [Core interfaces](https://github.com/saucerswaplabs/saucerswaplabs-core/tree/873d092321ac4872e16f5eb702cef770f9cd790f/contracts/interfaces)

Hiero's published HTS source at `55943b67d8aaba28b7f41feb69ddf4177987cfd4` defines distinct fixed, fractional and royalty schedule results and requires SUCCESS (22) for the query. The execution port accepts only complete empty schedules for both route tokens once the observer has validated successful query results. A failed, missing or nonempty schedule blocks this exact-volume route. The JSON-RPC Relay source at `5f04254af578b4e1fb4392b297290a5c36f5950d` confirms the native-to-EVM unit conversion. [HTS interface](https://github.com/hiero-ledger/hiero-contracts/blob/55943b67d8aaba28b7f41feb69ddf4177987cfd4/contracts/token-service/IHederaTokenService.sol) · [Relay constants](https://github.com/hiero-ledger/hiero-json-rpc-relay/blob/5f04254af578b4e1fb4392b297290a5c36f5950d/src/relay/lib/constants.ts)

These are source-level findings. The earlier delivery recorded HTTP 403 from the deployed explorer. The correction found no independently corroborated RouterV3 deployment ABI/runtime or numeric-to-alias record in these pinned sources. The previous candidate alias is not used as a production default. There are no bundled production code hashes, ABI attestations, or native fee quotes. The owner diagnostic can compare independently obtained runtime hashes against the relay at the same block as the pool checks.

## Implementation and offline verification

- `native.py` and `native_execution.py` build and sign the exact single-node Hedera HAPI packet using the SDK's Ed25519 or ECDSA primitive. They match the local export against a separately observed account public key and sanitize loader failures. The port receives the packet after a durable journal entry binds the payer, transaction ID, signed-packet SHA-384, operation and settlement bounds. Submission alone is insufficient to settle. The injected provider supplies an authoritative consensus record, and reconciliation checks its identity and any reported movements. Missing, mismatched and interrupted results retain UNKNOWN across restarts. One shared journal is required per payer. Legacy pending rows without a packet fingerprint remain blocked for independent reconciliation.
- `execution.py`, `evidence.py` and `opportunity.py` require preflight balance, association, allowance, account identity and code evidence. Each fee estimate must cover the exact unsigned transaction body and the appropriate signature profile, native service and gas. Transaction maximum fees are set in the on-wire protobuf. The comparison includes per-operation maximum costs and both venue fees, values HBAR at the fixed pool reserve ratio, and applies slippage and expiry. It includes a 10 HBAR reserve and bounds USDC approval to the required amount within 5000 USDC. Prerequisites are re-observed, quoted and compared before subsequent operations. Pool fees already reflected by the Router stay in the quote totals.
- `workers.py` and `main_bot.py` implement the Simulation scheduler, balance refresh and manual reload. The process defaults to 10 seconds between cycles and 300 seconds between periodic balance reads. Active or unresolved transactions defer reload. Only amount, profit threshold, interval, enabled state, log level and authorized mode are runtime controls. Tests supply a full-volume opposite-venue quote and native evidence for both directions. The shipped entry point has no opposite-venue implementation, signer or native submission provider. It reports market observations and cannot select Normal. The read-only VPS diagnostic is separate.
- `tools/check_saucerswap.py` accepts independently sourced runtime evidence and rejects conflicting pool alias configuration. Existing logging format, directories and rotation were preserved. Additional coverage is in `tests/test_correction.py`; the original suite was retained.

Python 3.12.14 with [Hiero SDK 0.3.0](https://pypi.org/project/hiero-sdk-python/0.3.0/), `eth-abi==5.2.0`, `pycryptodome==3.24.1` and `python-dotenv==1.2.4`. No dependency declaration changed.

Commands executed in the development checkout:

```sh
/tmp/mission-venv/bin/python -m tools.run_offline_tests
/tmp/mission-venv/bin/python -m pip --disable-pip-version-check check
```

**34/34 tests passed**, including the 17 original tests. The Linux runner denies socket creation with seccomp before discovery. Tests cover synthetic signatures for both key types, submitted HAPI body fields, success and failure, timeout and interrupt after journal commitment, contradictory records, shared payer protection, expiry, retry after confirmed outcomes, custom and incomplete fee rejection, deployment evidence parsing and matching, scheduler pacing, balance refresh, deferred reload, and Simulation without key access. Dependency consistency passed. No live connectivity test, real key signing, real approval, association, broadcast, or Normal enablement occurred.

## Owner VPS verification

1. Install dependencies and run the offline suite per the README. Configure the HTTPS Hedera Mainnet relay and the public wallet address in `.env`. Do not enter a private key for this procedure.
2. In an independent verified explorer, confirm that RouterV3, Factory and pair resolve to the three numeric IDs above. Confirm the pair alias maps to `0.0.1462797`. Compare the verified deployment ABI and any proxy target with `dex/saucerswap/abi/v1.json`, including payable status of the native HBAR sale, the exact-output HBAR buy, both quote methods and Factory binding. Obtain each independently reviewed runtime's Keccak-256 hash of decoded bytecode. Record the sources and observed block.
3. Create a local JSON evidence file with `chain_id` set to `295` and `router`, `factory` and `pool` objects. Each record requires `entity_id`, `evm_address` and `code_hash`. Supply only the independently confirmed addresses and hashes. Run the read-only diagnostic from the checkout:

   ```sh
   .venv/bin/python -m tools.check_saucerswap --debug --deployment-evidence /path/to/verified-saucerswap.json
   ```

   Review confirmed block-pinned code hashes, Factory and token ordering, decimals, exact-volume quotes, wallet balances and estimated relay gas in `logs/HBAR/`. To inspect the quotes before collecting the full evidence file, run the same command without `--deployment-evidence`. Supply `--verified-pool-alias` only after independently binding that alias to the fixed pool ID.
4. In the explorer or trusted read-only Mirror Node on the VPS, open the account record by numeric ID. Verify its public EVM address, the reported primitive public key type and bytes, and the USDC relationship, including association, freeze and KYC status. Use public records only. Check both USDC and WHBAR public token metadata for fixed, fractional and royalty fees. Keep the chain, account, token IDs, source and timestamps in the verification record. The diagnostic does not automatically attest those records. Avoid normalizing a missing fee schedule to an empty one.
5. The diagnostic reports Relay gas estimates separately. Native execution additionally needs a trusted provider that binds the account's independent public key and both HTS schedules to the route observation, supplies complete fee evidence per exact HAPI body and signing profile, communicates the enforced cap, and verifies the returned native transaction hash and consensus record. Reconcile any meaningful deployment, bytecode, token or fee discrepancy before considering a later authorized release.

## Deployment gate

**Blocked.** Independent deployed ABI/runtime and fixed-pool EVM alias evidence, verified mainnet account and HTS observations, complete native operation fee and cap evidence, a production native transport/record provider, and separate owner authorization remain required. The injectable execution and matching logic passed synthetic tests. The operator entry point remains read-only. KuCoin and exchange execution sequencing are outside this mission.
