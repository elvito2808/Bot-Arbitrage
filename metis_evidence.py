"""Consume an independent verifier's signed, short-lived observations for Normal."""
import base64
from dataclasses import asdict
from decimal import Decimal
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from time import monotonic, time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from balance_manager import Resource
from dex.netswap.config import CHAIN_ID
from dex.netswap.execution import Fee, intent_hash
from execution_model import FeeValue
from kucoin.client import FeePolicy
from kucoin.execution_adapter import AccountFees
from kucoin.transport import Credentials
from settlement import Attribution, Movement, Observation, Position
from trade_execution import Activation


class VerifiedSite:
    credentials = Path("/run/credentials/metis-bot.service")
    feed = Path("/run/metis-bot/normal-evidence.json")

    def __init__(self, dex, wallet, market):
        self.wallet = wallet
        self.uid = (self.credentials / "kucoin-uid").read_text().strip()
        self.order_credentials = Credentials(**json.loads((self.credentials / "kucoin-order").read_bytes()))
        self.read_key = sha256(market.rest.credentials.key.encode()).hexdigest()
        self.write_key = sha256(self.order_credentials.key.encode()).hexdigest()
        self.pins = asdict(dex.deployment)
        self.verifier = Ed25519PublicKey.from_public_bytes((self.credentials / "evidence-ed25519.pub").read_bytes())
        self.settlement = self

    def _read(self):
        try:
            envelope = json.loads(self.feed.read_bytes())
            payload = base64.b64decode(envelope["payload"], validate=True)
            self.verifier.verify(base64.b64decode(envelope["signature"], validate=True), payload)
            data = json.loads(payload)
            now, clock = time(), monotonic()
            start, end = data["observed_unix"], data["expires_unix"]
            if (not all(type(t) in (float, int) and isfinite(t) for t in (start, end))
                    or not start <= now < end or end - start > 10 or data["chain"] != CHAIN_ID
                    or data["wallet"] != self.wallet or data["uid"] != self.uid
                    or data["read_key_sha256"] != self.read_key or data["order_key_sha256"] != self.write_key
                    or data["deployment"] != self.pins):
                raise ValueError
            return data, clock - (now - start), clock + (end - now)
        except (InvalidSignature, ValueError, TypeError, KeyError, OSError, OverflowError):
            raise ValueError("verified Normal evidence unavailable, expired or outside approved scope") from None

    def load_key(self):
        return (self.credentials / "metis-signing-key").read_text().strip()

    def activation(self):
        data, _, _ = self._read()
        return Activation(**data["activation"])

    def account_audit(self):
        data, _, _ = self._read()
        return all(data["audit"].get(key) is True for key in
                   ("complete", "wallet_nonce", "classic_spot", "order_permission", "no_transfer_permission"))

    def token_evidence(self, quote, wallet):
        data, _, _ = self._read()
        route = data["routes"][quote.stable_token]
        return (wallet == self.wallet and route["block_hash"] == quote.block_hash and
                all(route.get(k) is True for k in ("deployed_abi", "proxy_identity", "exact_token_behavior")))

    def _fee_claim(self, quote, intent):
        data, _, _ = self._read()
        claim = data["fees"][quote.block_hash][quote.stable_token][intent.operation]
        if (claim["protocol_enforced"] is not True or claim["covers_late_and_reverted_inclusion"] is not True
                or type(claim["max_base_units"]) is not int or quote.amount > claim["max_base_units"]
                or not isinstance(claim["enforcement_reference"], str) or not claim["enforcement_reference"].strip()):
            raise ValueError("enforceable fee bound unavailable")
        return claim

    def enforced_fee(self, dex, intent, wallet, nonce, quote):
        claim = self._fee_claim(quote, intent)
        units, price = dex.diagnostic_gas(intent, quote, wallet)
        _, l1 = dex.price_gas(intent, quote, nonce, units, price)
        if l1 is None or units > claim["max_gas"] or price > claim["max_gas_price"]:
            raise ValueError("transaction outside evidenced fee envelope")
        return Fee(units, price, l1, claim["l1_maximum"], intent_hash(intent, wallet, nonce), quote.block_hash)

    def fee_enforceable(self, fee, intent, wallet, nonce, quote):
        claim = self._fee_claim(quote, intent)
        return (claim["l1_maximum"] == fee.l1_maximum and fee.gas <= claim["max_gas"]
                and fee.gas_price <= claim["max_gas_price"] and fee.intent_hash == intent_hash(intent, wallet, nonce))

    def account_fees(self, symbol, side):
        data, start, end = self._read()
        row = data["classic_fees"][symbol][side]
        if row["currency"] != "quote":
            raise ValueError("unsupported Classic deduction policy")
        return AccountFees(self.uid, symbol, side, FeePolicy("quote"), Decimal(row["rate"]),
                           start, end, row["ceiling_rounding"], row["tax_free"], row["discount_disabled"], True)

    def _value(self, resource, reference):
        data, start, end = self._read()
        row = data["values"][reference][resource.asset]
        return FeeValue(resource.asset, Decimal(row["maximum_rate"]), row["source"], start, end,
                        row["quality"], True, Decimal(row["exact_rate"]) if row.get("exact_rate") else None)

    def valuation(self, resource, quote):
        return self._value(resource, quote.block_hash)

    def stable_value(self, resource, reference, side):
        return self._value(resource, reference if isinstance(reference, str) else reference.block_hash)

    def attributed_principal(self, identity, block_hash, token):
        data, _, _ = self._read()
        row = data["transactions"].get(identity)
        if not row or row["block_hash"] != block_hash or row["token"] != token or row["complete"] is not True:
            return None
        return row["native_principal"], row["stable_principal"]

    @staticmethod
    def _positions(data, resources, start, end):
        positions = {}
        for row in data["positions"]:
            key = Resource(**row["resource"])
            if key in positions:
                raise ValueError("duplicate account position")
            if key in resources:
                positions[key] = Position(Decimal(row["available"]), Decimal(row["held"]), row["cursor"])
        return Observation(positions, start, end, data["source"], True).validate(resources, monotonic())

    def observe(self, resources):
        data, start, end = self._read()
        return self._positions(data, resources, start, end)

    def attribute(self, trade, before, actions):
        data, start, end = self._read()
        row = data["attributions"][trade]
        after = self._positions(data, before.positions.keys(), start, end)
        if (row["complete"] is not True or set(map(tuple, row["actions"])) != set(actions)
                or row["source"] != before.source or row["source"] != after.source):
            raise ValueError("incomplete or unrelated attribution window")
        for entry in row["windows"]:
            resource = Resource(**entry["resource"])
            if (entry["from"] != before.positions[resource].cursor or entry["through"] != after.positions[resource].cursor):
                raise ValueError("movement coverage mismatch")
        if {Resource(**w["resource"]) for w in row["windows"]} != before.positions.keys():
            raise ValueError("missing movement coverage")
        movements = tuple(Movement(Resource(**m["resource"]), m["cursor"], Decimal(m["available"]),
                                   Decimal(m["held"]), m["reference"], tuple(m["action"]) if m["action"] else None)
                          for m in row["movements"])
        return Attribution(after, movements, True)
