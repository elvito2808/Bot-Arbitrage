"""Quote-only fee references from successful transactions on the same route."""

import json
from pathlib import Path
import re

from web3.exceptions import Web3Exception
from eth_abi.exceptions import DecodingError

from network_read import RpcError, read_budget


def load_hashes(path):
    try:
        raw = json.loads(Path(path).read_text())
        if not isinstance(raw, dict) or raw.keys() - {"METIS"}:
            raise ValueError
        for sides in raw.values():
            if not isinstance(sides, dict) or sides.keys() - {"buy", "sell"}:
                raise ValueError
            for hashes in sides.values():
                if (not isinstance(hashes, list) or not 1 <= len(hashes) <= 5
                        or not all(isinstance(item, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", item)
                                   for item in hashes) or len({item.lower() for item in hashes}) != len(hashes)):
                    raise ValueError
        return raw
    except (OSError, ValueError, TypeError):
        raise ValueError("invalid Dry-Run fee transaction samples") from None


def read_samples(dex, side, hashes, *, router, methods, route, finalized):
    values = []
    for identity in hashes:
        try:
            with read_budget(4):
                if not isinstance(identity, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", identity):
                    continue
                identity = identity.lower()
                tx = dex.rpc("eth_getTransactionByHash", identity)
                if not isinstance(tx, dict) or tx.get("hash") != identity or tx.get("to") != router.address.lower():
                    continue
                method = methods[side]
                payload = tx.get("input")
                if not isinstance(payload, str) or not payload.startswith("0x"):
                    continue
                function, arguments = router.decode_function_input(payload)
                if function.fn_name != method or tuple(t.lower() for t in arguments["path"]) != route[side]:
                    continue
                observed = finalized(identity)
                if (observed is not None and observed.succeeded and observed.block_hash == tx.get("blockHash")
                        and observed.network_fee > 0):
                    values.append(observed.network_fee)
        except (RpcError, OSError, ValueError, KeyError, TypeError, Web3Exception, DecodingError):
            continue
    if not values:
        return None
    values.sort()
    # Upper middle observation avoids averaging away an actual recorded fee.
    return values[len(values) // 2], len(values)
