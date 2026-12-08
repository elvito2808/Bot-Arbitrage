"""Public Hedera observations for the read-only Worker."""

import json
from urllib.parse import urlencode
from urllib.request import build_opener

from .config import address, long_zero
from .rpc import NoRedirect, RpcError


class PublicMirror:
    def __init__(self):
        self._open = build_opener(NoRedirect()).open

    def _get(self, path):
        try:
            with self._open("https://mainnet-public.mirrornode.hedera.com/api/v1/" + path,
                            timeout=5) as response:
                body = response.read(2**20 + 1)
            if len(body) <= 2**20:
                result = json.loads(body)
                if isinstance(result, dict):
                    return result
        except (OSError, ValueError):
            pass
        raise RpcError("Hedera public Mirror Node observation unavailable")

    def contract_alias(self, entity_id):
        long_zero(entity_id)
        contract = self._get(f"contracts/{entity_id}")
        if contract.get("contract_id") != entity_id or contract.get("deleted") is not False:
            raise RpcError("Hedera Mirror Node contract identity mismatch")
        try:
            return address(contract.get("evm_address"))
        except ValueError:
            raise RpcError("Hedera Mirror Node contract alias unavailable") from None

    def token_fee_schedule_present(self, token):
        """Observe whether a published fungible-token schedule lists any custom fees."""
        long_zero(token)
        record = self._get(f"tokens/{token}")
        schedule = record.get("custom_fees")
        if (record.get("token_id") != token or record.get("type") != "FUNGIBLE_COMMON"
                or not isinstance(schedule, dict)):
            raise RpcError("Hedera token custom-fee observation unavailable")
        fixed = schedule.get("fixed_fees")
        fractional = schedule.get("fractional_fees")
        royalty = schedule.get("royalty_fees", [])
        if any(not isinstance(items, list) for items in (fixed, fractional, royalty)):
            raise RpcError("incomplete Hedera token custom-fee schedule")
        return bool(fixed or fractional or royalty)

    def relationship(self, wallet, token):
        long_zero(token)
        query = urlencode({"token.id": token})
        record = self._get(f"accounts/{address(wallet)}/tokens?{query}")
        rows, links = record.get("tokens"), record.get("links")
        if not isinstance(rows, list) or not isinstance(links, dict) or "next" not in links or links["next"] is not None:
            raise RpcError("incomplete Hedera token relationship response")
        if not rows:
            return "unassociated"
        if len(rows) != 1:
            raise RpcError("ambiguous Hedera token relationship response")
        row = rows[0]
        if (not isinstance(row, dict) or row.get("token_id") != token
                or row.get("freeze_status") not in {"NOT_APPLICABLE", "FROZEN", "UNFROZEN"}
                or row.get("kyc_status") not in {"NOT_APPLICABLE", "GRANTED", "REVOKED"}):
            raise RpcError("invalid Hedera token relationship response")
        if row["freeze_status"] == "FROZEN" or row["kyc_status"] == "REVOKED":
            return "restricted"
        return "associated"
