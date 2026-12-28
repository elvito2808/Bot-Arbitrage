"""Normal FOK planning from immutable shared public cache, never worker network pricing."""
from decimal import Decimal
from uuid import uuid4

from arbitrage import _fresh, _money
from balance_manager import Requirement
from execution_model import FeeValue, Plan, PreparedAction, ZERO
from .client import FeePolicy, rounded
from .execution import AccountFees, KuCoinExecution
from .price_manager import Request
from .transport import Unavailable
from owner_pricing import KUCOIN_SPOT_FEE


class CachedKuCoinExecution(KuCoinExecution):
    def __init__(self, client, port, account, request, cache, *, fees=None, validity=15, owner_fixed=False):
        if not isinstance(request, Request) or type(validity) is not int or validity <= 0:
            raise ValueError("invalid cached market request")
        if type(owner_fixed) is not bool or owner_fixed and fees is not None:
            raise ValueError("fixed owner policy is exclusive")
        super().__init__(client, port, account, request.symbol, fees, allow_orbs=True,owner_fixed=owner_fixed)
        self.owner_fixed=owner_fixed
        self.request, self.cache, self.validity = request, cache, validity

    def _fee(self, side):
        request = self.request
        policy = request.buy_policy if side=="buy" else request.sell_policy
        fixed = self.fees is None and (self.symbol == "METIS-USDT" or self.owner_fixed)
        if fixed:
            if policy != FeePolicy("quote") or request.fee != KUCOIN_SPOT_FEE:
                raise Unavailable("owner-fixed USDT fee policy mismatch")
            return policy, request.fee, None, float("inf"), True
        evidence = self.fees(self.symbol,side)
        if (not isinstance(evidence,AccountFees) or (evidence.account,evidence.symbol,evidence.side)!=(
                self.account,self.symbol,side) or evidence.policy!=policy or evidence.rate!=request.fee
                or not _fresh(evidence.received,evidence.expires,self.client.clock())
                or not all(v is True for v in (evidence.ceiling_rounding,evidence.tax_free,
                                               evidence.discount_accounted,evidence.independently_verified))):
            raise Unavailable("verified cached-order fee policy unavailable")
        valuation = evidence.kcs_valuation
        expiry = evidence.expires
        if policy.currency == "KCS":
            if (side=="sell" or not isinstance(valuation,FeeValue) or valuation.asset!="KCS"
                    or valuation.quality!="exact" or valuation.maximum_rate!=policy.kcs_price
                    or valuation.exact_rate!=policy.kcs_price
                    or not _fresh(valuation.observed,valuation.expires,self.client.clock())):
                raise Unavailable("bound KCS fee unavailable")
            expiry = min(expiry,valuation.expires,policy.expires)
        return policy,evidence.rate,valuation,expiry,False

    def frame(self):
        frame = self.cache.read(self.request,validity=self.validity)
        if frame is None:
            raise Unavailable("shared KuCoin price missing or expired")
        return frame

    def plan(self, side, net):
        if side not in ("buy","sell") or net!=self.request.amount:
            raise Unavailable("cached volume or side mismatch")
        frame = self.frame()
        policy,rate,valuation,fee_expiry,fixed = self._fee(side)
        quote = frame.buy if side=="buy" else frame.sell
        buy = side=="buy"
        gross,fee_bound = quote.bound,quote.fee_bound
        if fixed and self.symbol=="METIS-USDT":
            fee_bound = rounded(gross*rate,frame.quote_step)
        if not buy and gross < fee_bound:
            raise Unavailable("invalid cached FOK floor")
        required = [Requirement(self.stable,gross,fee_bound if policy.currency=="quote" else ZERO,ZERO)
                    if buy else Requirement(self.base,net,ZERO,ZERO)]
        if quote.kcs_debit:
            required.append(Requirement(self.kcs,ZERO,quote.kcs_debit,ZERO))
        expires = min(frame.expires_mono, self.client.clock() + frame.expires-self.cache.wall(),fee_expiry)

        def current():
            try:
                return (self.client.clock()<expires and self.frame()==frame and self._fee(side)[3]>self.client.clock())
            except Unavailable:
                return False

        def prepare():
            oid=uuid4().hex
            payload={"clientOid":oid,"symbol":self.symbol,"side":side,"type":"limit","timeInForce":"FOK",
                     "price":format(quote.limit,"f"),"size":format(quote.size,"f")}
            proof={"payload":payload,"net":str(net),"fee_currency":quote.fee_currency,
                   "maximum_quote":str(gross+fee_bound if buy else ZERO),
                   "minimum_quote":str(gross-fee_bound if not buy else ZERO),
                   "kcs_price":str(policy.kcs_price) if policy.currency=="KCS" else None,
                   "account":self.account,"valuation":valuation.record() if valuation else None,
                   "tax_free":True,"owner_fixed":fixed,"rate":str(rate),
                   "increment":str(frame.quote_step if policy.currency=="quote" else policy.increment),
                   "price_request":self.request.key, "fee_expiry":None if fixed else fee_expiry}
            return PreparedAction(oid,proof,lambda: self.port.submit(payload.copy()))
        return Plan("fok",net,(-gross if buy else gross)-fee_bound,tuple(required),expires,current,prepare,
                    (self.base,self.stable,self.kcs) if quote.kcs_debit else (self.base,self.stable),
                    display_price=quote.gross/net)

    def completion_current(self, proof):
        # Quote expiry does not widen/replace a previously frozen order. An
        # expired account-fee verification, however, cannot authorize a debit.
        try:
            policy,rate,valuation,expiry,fixed=self._fee(proof["payload"]["side"])
            return (proof["price_request"]==self.request.key and proof["rate"]==str(rate)
                    and proof["owner_fixed"] is fixed and self.client.clock()<expiry
                    and (fixed or self.client.clock()<proof["fee_expiry"]))
        except (Unavailable,KeyError,TypeError):
            return False

    def native_fee_bound(self, actual):
        if self.symbol!="METIS-USDT" or any(k!="METIS" for k,_ in actual.fees):
            raise Unavailable("native fee valuation unavailable")
        frame=self.frame()
        return sum(v for _,v in actual.fees)*(frame.buy.bound+frame.buy.fee_bound)/frame.amount
