"""Public Hedera observations for the read-only Worker."""

from base64 import b64decode
import json
import re
from urllib.parse import urlencode
from http.client import HTTPException
from urllib.request import Request

from network_read import ReadRequests

from .config import CHAIN_ID, address, long_zero
from .evidence import ContractRecord, DeploymentEvidence, runtime_hash
from .rpc import RpcError, failure_reason, https_opener


class PublicMirror:
    def __init__(self, *, ipv4=False):
        self._open = https_opener(ipv4).open
        self._requests = ReadRequests()

    def _get(self, path):
        return self._json(path)

    def _json(self, path, *, data=None):
        url = "https://mainnet-public.mirrornode.hedera.com/api/v1/" + path
        request = url if data is None else Request(url, data=data, headers={"Content-Type": "application/protobuf"})
        def exchange(timeout):
            with self._open(request, timeout=timeout) as response:
                body = response.read(2**20 + 1)
            if len(body) <= 2**20:
                result = json.loads(body)
                if isinstance(result, dict):
                    return result
            raise ValueError

        try:
            return self._requests.call(exchange, 5)
        except (OSError, HTTPException, ValueError) as error:
            raise RpcError(f"Hedera Mirror Node: {failure_reason(error)}") from None

    def _contract(self, entity_id):
        long_zero(entity_id)
        contract = self._get(f"contracts/{entity_id}")
        if contract.get("contract_id") != entity_id or contract.get("deleted") is not False:
            raise RpcError("Hedera Mirror Node contract identity mismatch")
        return contract

    def contract_alias(self, entity_id):
        try:
            return address(self._contract(entity_id).get("evm_address"))
        except ValueError:
            raise RpcError("Hedera Mirror Node contract alias unavailable") from None

    def deployment_evidence(self, dex, block):
        """Compare each numeric deployment with an independent runtime-bytecode source."""
        records = []
        for entity, target in ((dex.deployment.router, dex.router), (dex.deployment.factory, dex.factory),
                               (dex.deployment.pool, dex.pool)):
            row = self._contract(entity)
            try:
                alias = address(row.get("evm_address"))
            except ValueError:
                raise RpcError("Hedera Mirror Node contract address unavailable") from None
            if target not in (alias, long_zero(entity)):
                raise RpcError("Hedera runtime address mismatch")
            records.append(ContractRecord(entity, target, runtime_hash(row.get("runtime_bytecode"))))
        evidence = DeploymentEvidence(CHAIN_ID, *records)
        evidence.check(dex, block)
        return evidence

    def public_account_profile(self, wallet):
        wallet = address(wallet)
        row = self._get(f"accounts/{wallet}")
        key = row.get("key")
        try:
            payer = row.get("account")
            long_zero(payer)
            if address(row.get("evm_address")) != wallet or row.get("deleted") is not False:
                raise ValueError
            if not isinstance(key, dict) or key.get("_type") not in {"ED25519", "ECDSA_SECP256K1"}:
                raise ValueError
            key_bytes = bytes.fromhex(key["key"])
            if len(key_bytes) != (32 if key["_type"] == "ED25519" else 33):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            raise RpcError("Hedera primitive account profile unavailable") from None
        return payer, key["_type"], key_bytes

    def estimate_hapi(self, packet, *, now):
        rate = self._get("network/exchangerate").get("current_rate")
        if (not isinstance(rate, dict)
                or any(type(rate.get(k)) is not int or rate[k] <= 0
                       for k in ("expiration_time", "hbar_equivalent", "cent_equivalent"))
                or rate["expiration_time"] <= now):
            raise RpcError("current Hedera exchange rate unavailable")
        fee = self._json("network/fees?mode=STATE", data=packet).get("total")
        if type(fee) is not int or fee <= 0:
            raise RpcError("positive Hedera HAPI fee estimate unavailable")
        numerator = fee * rate["hbar_equivalent"]
        return -(-numerator // rate["cent_equivalent"])

    def consensus_transaction(self, transaction_id):
        """Read one root consensus record without inferring operation-level deltas."""
        if not isinstance(transaction_id, str):
            raise ValueError("invalid Hedera transaction ID")
        match = re.fullmatch(r"(0\.0\.[1-9][0-9]*)[-@]([1-9][0-9]*)[-.]([0-9]{9})", transaction_id)
        if match is None:
            raise ValueError("invalid Hedera transaction ID")
        payer, seconds, nanos = match.groups()
        long_zero(payer)
        identity = f"{payer}-{seconds}-{nanos}"
        result = self._get(f"transactions/{identity}?nonce=0&scheduled=false")
        rows = result.get("transactions")
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise RpcError("Hedera root consensus record unavailable or ambiguous")
        row = rows[0]
        try:
            fingerprint = b64decode(row.get("transaction_hash", ""), validate=True)
        except (TypeError, ValueError):
            raise RpcError("invalid Hedera consensus transaction hash") from None
        fee, stamp, outcome = row.get("charged_tx_fee"), row.get("consensus_timestamp"), row.get("result")
        if (row.get("transaction_id") != identity or type(row.get("nonce")) is not int or row["nonce"] != 0
                or row.get("scheduled") is not False or len(fingerprint) != 48
                or type(fee) is not int or fee < 0 or not isinstance(stamp, str)
                or not re.fullmatch(r"[1-9][0-9]*\.[0-9]{9}", stamp)
                or not isinstance(outcome, str) or not re.fullmatch(r"[A-Z][A-Z_0-9]{0,100}", outcome)):
            raise RpcError("invalid Hedera consensus transaction record")
        return fingerprint.hex(), stamp, outcome, fee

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
