"""Indicative gas pricing for unfunded METIS paper swaps using read-only evidence."""
import json
from eth_abi import decode
from eth_abi.exceptions import DecodingError
from eth_utils import keccak

from dex.netswap.client import ABI
from dex.netswap.config import METIS, M_USDC, PAIR, ROUTER, USDC_PAIR
from dex.saucerswap.rpc import RpcError, quantity


class PaperGas:
    def __init__(self, path):
        self.path = path
        self.cache = {}

    def estimate(self, dex, quote, intent, wallet):
        # No on-chain nonce lookup. This is only an unsigned size estimate.
        nonce = 2**64 - 2
        try:
            total, _ = dex.estimate_network_fee(intent, quote, wallet, nonce)
            if total <= 0:
                raise RpcError("empty gas estimate")
            return total, "RPC eth_estimateGas and L1 oracle", quote.expires
        except (OSError, RpcError):
            pass
        key = (dex.stable_token, intent.operation)
        sample = self.cache.get(key)
        if not sample or dex.clock() >= sample[0]:
            sample = self._sample(dex, quote, intent)
            self.cache[key] = sample
        expiry, gas, identity = sample
        if dex.clock() >= expiry:
            raise RpcError("paper gas evidence expired")
        price = quantity(dex.rpc("eth_gasPrice"))
        total, _ = dex.price_gas(intent, quote, nonce, gas, price)
        dex.require_current(quote, intent)
        return total, f"indicative finalized route gas x1.25, current gas price and L1 oracle; tx={identity}", min(expiry, quote.expires)

    def _sample(self, dex, quote, intent):
        side = intent.operation.lower()
        stable = "m.USDC" if dex.stable_token == M_USDC else "m.USDT"
        pair = USDC_PAIR if dex.stable_token == M_USDC else PAIR
        try:
            configured = json.loads(self.path.read_text())[stable][side]
        except (FileNotFoundError, KeyError):
            configured = []
        if not isinstance(configured, list) or len(configured) > 8:
            raise RpcError("invalid paper gas sample list")
        if not configured:
            height = quantity(quote.block)
            topic = "0x" + keccak(text="Swap(address,uint256,uint256,uint256,uint256,address)").hex()
            logs = dex.rpc("eth_getLogs", {"address": pair, "topics": [topic],
                           "fromBlock": hex(max(0, height - 255)), "toBlock": quote.block})
            configured = [row["transactionHash"] for row in reversed(logs)
                          if row.get("address", "").lower() == pair and row.get("topics", [])[:1] == [topic]][:8]
        method = "swapTokensForExactMetis" if side == "buy" else "swapExactMetisForTokens"
        route = (dex.stable_token, METIS) if side == "buy" else (METIS, dex.stable_token)
        samples = []
        for identity in configured:
            observed = dex.finalized_transaction(identity)
            if not observed or not observed.succeeded or observed.target != ROUTER:
                continue
            tx = dex.rpc("eth_getTransactionByHash", identity)
            if not isinstance(tx, dict) or tx.get("hash") != identity or tx.get("blockHash") != observed.block_hash:
                continue
            try:
                data = bytes.fromhex(tx["input"].removeprefix("0x"))
                if data[:4] != intent.data[:4] or decode(ABI[method][0], data[4:])[2 if side == "buy" else 1] != route:
                    continue
            except (DecodingError, ValueError, TypeError, KeyError, AttributeError):
                continue
            block = dex.rpc("eth_getBlockByNumber", tx["blockNumber"], False)
            if not isinstance(block, dict) or block.get("hash") != observed.block_hash:
                continue
            age = dex.wall_clock() - quantity(block["timestamp"])
            # The finalized helper verified a positive effective price equal to the tx gas price.
            gas = (observed.network_fee - (observed.separate_l1_fee or 0)) // quantity(tx["gasPrice"])
            if 0 <= age < 7 * 86400 and gas >= 21000:
                samples.append((gas, identity, dex.clock() + min(60, 7 * 86400 - age)))
        if not samples:
            raise RpcError(f"no recent finalized gas evidence for {stable} {side}")
        gas, identity, expiry = max(samples)
        return expiry, (gas * 5 + 3) // 4, identity
