"""Deployment and fee observations required by the native execution port."""

from dataclasses import dataclass
import re

from Crypto.Hash import keccak

from .config import CHAIN_ID, address
from .rpc import RpcError


def runtime_hash(code):
    if not isinstance(code, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})+", code):
        raise RpcError("missing or malformed deployed runtime bytecode")
    return "0x" + keccak.new(digest_bits=256, data=bytes.fromhex(code[2:])).hexdigest()


@dataclass(frozen=True)
class ContractRecord:
    entity_id: str
    evm_address: str
    code_hash: str


@dataclass(frozen=True)
class DeploymentEvidence:
    """Independent verified explorer records, including the reviewed implementation ABI.

    Obtain these records separately from the quote relay. No mainnet records are
    bundled. A provider observation cannot independently approve itself.
    """

    chain_id: int
    router: ContractRecord
    factory: ContractRecord
    pool: ContractRecord

    @classmethod
    def from_document(cls, document):
        try:
            if set(document) != {"chain_id", "router", "factory", "pool"}:
                raise ValueError
            records = [ContractRecord(**document[name]) for name in ("router", "factory", "pool")]
            for record in records:
                address(record.evm_address)
                if not re.fullmatch(r"0x[0-9a-f]{64}", record.code_hash):
                    raise ValueError
            return cls(document["chain_id"], *records)
        except (ValueError, KeyError, TypeError):
            raise ValueError("invalid verified deployment document") from None

    def check(self, dex, block):
        if self.chain_id != CHAIN_ID:
            raise RpcError("deployment evidence is for a different chain")
        for record, entity_id, expected_address in (
            (self.router, dex.deployment.router, dex.router),
            (self.factory, dex.deployment.factory, dex.factory),
            (self.pool, dex.deployment.pool, dex.pool),
        ):
            if record.entity_id != entity_id or address(record.evm_address) != expected_address:
                raise RpcError("independent deployment mapping does not match the fixed route")
            if runtime_hash(dex.rpc("eth_getCode", expected_address, block)) != record.code_hash:
                raise RpcError("deployed runtime differs from independently reviewed bytecode")
