"""Protected QS06 evidence boundary. No default or inferred Normal approvals."""
from decimal import Decimal
from time import time, monotonic
import re

from shared_control import read_config
from dex.quickswap.config import PAIR, ROUTER, CHAIN_ID
from execution_model import FeeValue
from kucoin.execution import AccountFees
from kucoin.client import FeePolicy
from arbitrage import _fresh, _money
from config import address


class Qualification:
    """Only a locally provisioned, separately reviewed record may arm Normal.

    The short-lived POL observation is independently refreshed by the qualified
    source outside the worker. A missing, changed or stale record fails closed.
    This module never fabricates certification or fetches a live quote.
    """
    def __init__(self,path,uid,wallet,*,owner=0,wall=time,clock=monotonic):
        self.path,self.uid,self.wallet,self.owner=path,uid,address(wallet),owner
        self.wall,self.clock=wall,clock
        self.revision=self._read()["review"]

    def _read(self):
        raw=read_config(self.path,owner=self.owner,private=True)
        if (set(raw)!={"schema","review","account","wallet","chain","base","quote","pool","router",
                      "token_valid_until","fee","pol"} or raw["schema"]!=1
                or not isinstance(raw["review"],str) or not re.fullmatch(r"[a-f0-9]{40,64}",raw["review"])
                or raw["account"]!=self.uid or raw["wallet"]!=self.wallet or raw["chain"]!=CHAIN_ID
                or (raw["base"],raw["quote"],raw["pool"],raw["router"])!=(PAIR.base,PAIR.quote,PAIR.pool,ROUTER)
                or type(raw["token_valid_until"]) not in (int,float) or not self.wall()<raw["token_valid_until"]<=self.wall()+86400*30):
            raise ValueError("Missing or expired reviewed Polygon qualification")
        if getattr(self,"revision",raw["review"])!=raw["review"]:
            raise ValueError("Reviewed qualification changed; stop and review")
        return raw

    def _times(self,item,maximum):
        observed,expires=item["observed_at"],item["expires_at"]
        now=self.wall()
        if not _fresh(observed,expires,now) or expires-observed>maximum:
            raise ValueError("Stale reviewed fee evidence")
        mono=self.clock()
        return mono+observed-now, mono+expires-now

    def fee(self,symbol,side):
        if symbol!="ORBS-USDT" or side not in ("buy","sell"):raise ValueError("Invalid reviewed market")
        item=self._read()["fee"]
        if (set(item)!={"rate","currency","observed_at","expires_at","ceiling_rounding","tax_free","discount_accounted"}
                or item["currency"]!="USDT" or any(item[k] is not True for k in ("ceiling_rounding","tax_free","discount_accounted"))
                or not isinstance(item["rate"],str)):
            raise ValueError("Only reviewed tax-free USDT ORBS fee policy is supported")
        rate=Decimal(item["rate"])
        if not _money(rate) or rate>=1:raise ValueError("Invalid reviewed fee rate")
        observed,expires=self._times(item,86400)
        return AccountFees(self.uid,symbol,side,FeePolicy("quote"),rate,observed,expires,True,True,True,True)

    def pol(self,resource,quote):
        item=self._read()["pol"]
        if (set(item)!={"rate","quality","observed_at","expires_at","source"} or not isinstance(item["rate"],str)
                or item["quality"] not in ("bounded","exact")):
            raise ValueError("Invalid independently reviewed POL valuation")
        observed,expires=self._times(item,60)
        rate=Decimal(item["rate"])
        return FeeValue("POL",rate,item["source"],observed,expires,item["quality"],True,
                        rate if item["quality"]=="exact" else None)

    def token(self,q,wallet):
        try:return address(wallet)==self.wallet and bool(self._read())
        except Exception:return False

    def ready(self):
        try:
            self._read()
            self.fee("ORBS-USDT","buy")
            self.pol(None,None)
            return True
        except Exception:return False
