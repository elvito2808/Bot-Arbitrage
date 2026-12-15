"""Stage 8 venue adapters over the existing DEX builders and injected ledger ports."""

from dataclasses import dataclass, replace
from decimal import Decimal

from arbitrage import _fresh
from balance_manager import Requirement, Resource
from dex.netswap.config import CHAIN_ID, M_USDT, NATIVE_SCALE, STABLE_SCALE
from dex.netswap.execution import Receipt as MetisReceipt, bounded_steps, intent_hash, sign_intent, verified_nonce
from dex.saucerswap.config import HBAR_SCALE, USDC_SCALE, address, long_zero
from dex.saucerswap.execution import Status, check_preflight, required_operations
from dex.saucerswap.native import sign_body
from dex.saucerswap.native_execution import validate_record
from dex.saucerswap.rpc import RpcError
from execution_model import Actual, FeeValue, Plan, PreparedAction, ZERO


def _dex_actual(base_key, stable_key, side, fee, base, stable, rate, success, identity):
    debits = [(base_key, fee)]
    if base and side == "sell":
        debits.append((base_key, base))
    if stable and side == "buy":
        debits.append((stable_key, stable))
    credits = (((base_key, base),) if side == "buy" else ((stable_key, stable),)) if base else ()
    return Actual("success" if success else "failed", base, -stable if side == "buy" else stable,
                  fee * rate.maximum_rate if rate else ZERO, tuple(debits), ((base_key.asset, fee),), identity, credits, rate)


def _valuation(provider, resource, quote, now):
    evidence = provider(resource, quote) if provider else None
    if (not isinstance(evidence, FeeValue) or evidence.asset != resource.asset
            or not _fresh(evidence.observed, evidence.expires, now)):
        raise RpcError("independently evidenced native fee valuation unavailable")
    return evidence


class SaucerExecution:
    name = "SaucerSwap"

    def __init__(self, native, eligibility, valuation=None):
        self.native, self.eligibility, self.valuation = native, eligibility, valuation
        account = long_zero(native.account_id)
        self.base = Resource(self.name, account, "hedera-mainnet", "HBAR")
        self.stable = Resource(self.name, account, "hedera-mainnet", "USDC")

    def available(self):
        dex = self.native.dex
        dex.connect()
        block = dex.rpc("eth_blockNumber")
        block_hash = dex._block_hash(block)
        b = dex.balances(self.native.account_address, block)
        if dex._block_hash(block) != block_hash:
            raise RpcError("Hedera balance block was reorganized")
        return {self.base: Decimal(b.hbar_units) / HBAR_SCALE, self.stable: Decimal(b.usdc_units) / USDC_SCALE}

    def plan(self, side, net):
        native, dex = self.native, self.native.dex
        quote = dex.quote()
        if quote.amount != net:
            raise RpcError("HBAR quote size mismatch")
        account = native._observe(quote)
        if self.eligibility(account, quote) is not True:
            raise RpcError("HTS association/freeze/KYC evidence unavailable")
        swap = dex.prepare(side.upper(), quote, native.account_address)
        balances = dex.balances(native.account_address, quote.block)
        operations = required_operations(dex.settings, swap, balances, account.usdc_associated)
        drafts = native._build(operations, swap, quote)
        fees = {op: native._fee(body, account.public_key) for op, (_, body) in drafts.items()}
        check_preflight(dex.settings, swap, balances, account.usdc_associated, fees)
        maximum = sum(fee.enforced_maximum_tinybars for fee in fees.values())
        operation = operations[0]
        identity, body = drafts[operation]
        limit = Decimal(swap.usdc_limit) / USDC_SCALE
        rate = _valuation(self.valuation, self.base, quote, dex.clock())
        buy = side == "buy"

        def current():
            dex.require_current(quote, swap)
            return True

        def prepare():
            try:
                packet, fingerprint, _ = sign_body(body, account.public_key, native._key_export())
            except Exception:
                raise RpcError("native key matching or signing failed") from None
            proof = {"hash": fingerprint, "account": self.base.account, "operation": operation, "side": side,
                     "base": quote.hbar_units, "stable": swap.usdc_limit,
                     "maximum": fees[operation].enforced_maximum_tinybars, "valuation": rate.record()}
            return PreparedAction(identity, proof, lambda: native.port.submit(packet))

        requirements = [Requirement(self.base, ZERO if buy else net, Decimal(maximum) / HBAR_SCALE,
                                    dex.settings.reserve)]
        if buy:
            requirements.append(Requirement(self.stable, limit, ZERO, ZERO))
        return Plan(operation, net, (-limit if buy else limit) - Decimal(maximum) / HBAR_SCALE * rate.maximum_rate,
                    tuple(requirements), min(quote.expires, rate.expires), current, prepare, (self.base, self.stable))

    def reconcile(self, identity, proof, timeout):
        if proof["account"] != self.base.account:
            return None
        side = proof["side"]
        record = self.native.port.record(identity, timeout)
        receipt = validate_record(record, proof["hash"], proof["operation"], proof["maximum"], proof["base"],
                                  proof["stable"] * (1 if side == "buy" else -1))
        if (receipt is None or receipt.transaction_id != identity or receipt.actual_fee is None
                or receipt.status not in (Status.SUCCESS, Status.FAILED)):
            return None
        swap = proof["operation"] == "swap" and receipt.status == Status.SUCCESS
        if swap and (receipt.hbar_units != proof["base"] or not receipt.usdc_units):
            return None
        return _dex_actual(self.base, self.stable, side, Decimal(receipt.actual_fee) / HBAR_SCALE,
                           Decimal(receipt.hbar_units) / HBAR_SCALE if swap else ZERO,
                           Decimal(receipt.usdc_units) / USDC_SCALE if swap else ZERO,
                           FeeValue.read(proof["valuation"]), receipt.status == Status.SUCCESS, identity)


@dataclass(frozen=True)
class MetisRecord:
    receipt: MetisReceipt
    native_principal: int
    stable_principal: int
    actual_l1_fee: int
    actual_l2_fee: int
    complete_deltas: bool
    side: str | None = None


class NetSwapExecution:
    name = "NetSwap"

    def __init__(self, dex, wallet, port, key, token_evidence, valuation=None, *, stable_value=None):
        self.direct = token_evidence is None
        if not self.direct and dex.stable_token != M_USDT and stable_value is None:
            raise ValueError("m.USDC requires verified USDT settlement valuation")
        self.stable_value = stable_value
        self.dex, self.port, self.key = dex, port, key
        self.token_evidence, self.valuation = token_evidence, valuation
        self.wallet = address(wallet)
        self.base = Resource(self.name, self.wallet, "metis-1088", "METIS")
        self.stable = Resource(self.name, self.wallet, "metis-1088",
                               "m.USDT" if dex.stable_token == M_USDT else "m.USDC")

    def available(self):
        self.dex.connect()
        b = self.dex.balances(self.wallet)
        return {self.base: Decimal(b.native) / NATIVE_SCALE, self.stable: Decimal(b.stable) / STABLE_SCALE}

    def plan(self, side, net):
        dex = self.dex
        quote = dex.quote()
        if Decimal(quote.amount) / NATIVE_SCALE != net or (not self.direct and self.token_evidence(quote, self.wallet) is not True):
            raise RpcError("verified NetSwap token behavior or exact volume unavailable")
        balances = dex.balances(self.wallet, quote.block)
        evidence = verified_nonce(self.port, self.wallet, quote)
        nonce = evidence.confirmed
        steps, maximum = bounded_steps(dex, side.upper(), quote, self.wallet, balances, self.port.estimate, nonce, direct=self.direct)
        intent, fee = steps[0]
        operation = "swap"
        buy = side == "buy"
        limit = Decimal(steps[-1][0].limit) / STABLE_SCALE
        rate = None if self.direct else _valuation(self.valuation, self.base, quote, dex.clock())

        stable_rate = self.stable_value(self.stable, quote, side) if self.stable_value else None
        if self.stable_value and (not isinstance(stable_rate, FeeValue) or stable_rate.asset != self.stable.asset
                or stable_rate.quality != "exact" or stable_rate.exact_rate != stable_rate.maximum_rate
                or not _fresh(stable_rate.observed, stable_rate.expires, dex.clock())):
            raise RpcError("guaranteed stable-to-USDT rate unavailable")
        cash_limit = limit * stable_rate.exact_rate if stable_rate else limit

        def current():
            dex.require_current(quote, intent)
            if buy and not intent.limit <= dex.balances(self.wallet).allowance <= dex.settings.allowance_cap * STABLE_SCALE:
                return False
            return verified_nonce(self.port, self.wallet, quote) == evidence

        def prepare():
            identity, packet = sign_intent(intent, fee, self.wallet, nonce, self.key)
            proof = {"stable_token": dex.stable_token, "wallet": self.wallet, "target": intent.target, "nonce": nonce, "operation": operation,
                     "side": side, "base": quote.amount, "stable": intent.limit, "maximum": maximum,
                     "chain": CHAIN_ID, "intent_hash": intent_hash(intent, self.wallet, nonce),
                     "signed_hash": identity, "nonce_block": evidence.block_hash,
                     "intent": {"target": intent.target, "data": intent.data.hex(), "value": intent.value,
                                "limit": intent.limit, "deadline": intent.deadline, "operation": intent.operation},
                     "l1_max": fee.l1_maximum, "l2_max": fee.gas * fee.gas_price, "valuation": rate.record() if rate else None}
            if stable_rate:
                proof["stable_value"] = stable_rate.record()
            return PreparedAction(identity, proof, lambda: self.port.submit(packet))

        requirements = [Requirement(self.base, ZERO if buy else net, Decimal(maximum) / NATIVE_SCALE,
                                    dex.settings.reserve)]
        if buy:
            requirements.append(Requirement(self.stable, limit, ZERO, ZERO))
        cost = quote.owner_cost(side) if self.direct else Decimal(maximum) / NATIVE_SCALE * rate.maximum_rate
        return Plan(operation, net, (-cash_limit if buy else cash_limit) - cost,
                    tuple(requirements), min(quote.expires, rate.expires if rate else quote.expires, stable_rate.expires if stable_rate else quote.expires), current, prepare, (self.base, self.stable),
                    display_price=quote.buy_price if buy else quote.sell_price)

    def reconcile(self, identity, proof, timeout):
        if proof.get("stable_token", M_USDT) != self.dex.stable_token:
            return None
        record = self.port.receipt(identity, timeout)
        if (not isinstance(record, MetisRecord) or record.complete_deltas is not True
                or proof["signed_hash"] != identity or proof["chain"] != CHAIN_ID):
            return None
        receipt = record.receipt
        if (not isinstance(receipt, MetisReceipt) or receipt.hash != identity
                or receipt.sender != proof["wallet"] or receipt.sender != self.wallet
                or receipt.target != proof["target"] or type(receipt.nonce) is not int
                or receipt.nonce != proof["nonce"] or receipt.chain_id != CHAIN_ID
                or receipt.canonical is not True or receipt.status not in (Status.SUCCESS, Status.FAILED)):
            return None
        native, stable, l1, l2 = (record.native_principal, record.stable_principal,
                                   record.actual_l1_fee, record.actual_l2_fee)
        if (any(type(v) is not int or v < 0 for v in (native, stable, l1, l2, receipt.fee))
                or (not self.direct and l1 > proof["l1_max"]) or l2 > proof["l2_max"] or receipt.fee != l1 + l2):
            return None
        swap = proof["operation"] == "swap" and receipt.status == Status.SUCCESS
        buy = proof["side"] == "buy"
        if ((swap and self.direct and record.side != proof["side"])
                or (not swap and (native or stable))
                or (swap and (native != proof["base"] or not stable
                              or (stable > proof["stable"] if buy else stable < proof["stable"])))):
            return None
        actual = _dex_actual(self.base, self.stable, proof["side"], Decimal(receipt.fee) / NATIVE_SCALE,
                           Decimal(native) / NATIVE_SCALE, Decimal(stable) / STABLE_SCALE,
                           FeeValue.read(proof["valuation"]) if proof["valuation"] else None, receipt.status == Status.SUCCESS, identity)
        if self.stable_value and swap:
            observed = self.stable_value(self.stable, identity, proof["side"])
            if (not isinstance(observed, FeeValue) or observed.asset != self.stable.asset
                    or observed.quality != "exact" or not _fresh(observed.observed, observed.expires, self.dex.clock())):
                return None
            return replace(actual, cash=actual.cash * observed.exact_rate, cash_valuation=observed)
        return actual
