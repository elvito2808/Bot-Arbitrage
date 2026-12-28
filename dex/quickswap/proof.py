"""Fixed Polygon swap claim evidence shared by isolated execution and the coordinator."""
import re

from eth_abi import decode

from config import address
from execution_model import FeeValue
from owner_pricing import QUICKSWAP_NETWORK_USDT
from .client import SWAP, calldata
from .config import CHAIN_ID, PAIR, ROUTER


def validate_proof(identity, proof):
    """Check all unsigned fields and exact calldata before a durable nonce claim."""
    try:
        tx = proof["transaction"]
        if set(tx) != {"to", "value", "data", "chainId", "nonce", "type", "gas",
                       "maxFeePerGas", "maxPriorityFeePerGas"}:
            raise ValueError
        fields = ("value", "chainId", "nonce", "type", "gas", "maxFeePerGas", "maxPriorityFeePerGas")
        if any(type(tx[k]) is not int for k in fields):
            raise ValueError
        wallet = address(proof["wallet"])
        if (proof["wallet"] != wallet or not int(wallet, 16) or proof["signed_hash"] != identity
                or not re.fullmatch(r"0x[0-9a-f]{64}", identity)
                or not re.fullmatch(r"0x[0-9a-fA-F]{64}", proof["nonce_block"])
                or proof["chain"] != CHAIN_ID or tx["chainId"] != CHAIN_ID or tx["type"] != 2
                or address(tx["to"]) != ROUTER or tx["value"] != 0
                or proof["nonce"] != tx["nonce"] or not 0 <= tx["nonce"] < 2**64 - 1
                or not 21000 <= tx["gas"] < 2**64
                or not 0 < tx["maxPriorityFeePerGas"] <= tx["maxFeePerGas"] < 2**256
                or proof["maximum"] != tx["gas"] * tx["maxFeePerGas"]
                or not 0 < proof["maximum"] < 2**256 or proof["side"] not in ("buy", "sell")):
            raise ValueError
        amount, limit, path, recipient, deadline = decode(SWAP, bytes.fromhex(tx["data"][10:]))
        buy = proof["side"] == "buy"
        method = "swapTokensForExactTokens" if buy else "swapExactTokensForTokens"
        if (amount != PAIR.amount or not limit or not deadline or recipient != wallet
                or path != ((PAIR.quote, PAIR.base) if buy else (PAIR.base, PAIR.quote))
                or calldata(method, amount, limit, path, recipient, deadline) != tx["data"]
                or proof["limit"] != limit or proof["amount"] != amount):
            raise ValueError
        # Legacy independently valued claims remain exactly recoverable.
        if "owner_cost" in proof:
            if proof["owner_cost"] != str(QUICKSWAP_NETWORK_USDT) or proof["valuation"] is not None:
                raise ValueError
            valuation = None
        else:
            valuation = FeeValue.read(proof["valuation"])
            if valuation.asset != "POL":
                raise ValueError
        return tx, wallet, valuation
    except Exception:
        raise ValueError("invalid QuickSwap signed swap proof") from None
