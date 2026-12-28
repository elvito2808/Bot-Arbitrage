"""Protected reviewed evidence plus independent, read-only runtime observations."""
from decimal import Decimal, localcontext
from threading import Lock
from time import time, monotonic
import re

from shared_control import read_config
from dex.quickswap.config import PAIR, ROUTER, FACTORY, CHAIN_ID
from execution_model import FeeValue
from kucoin.execution import AccountFees
from kucoin.client import FeePolicy, number
from arbitrage import _fresh, _money
from config import address

POL_SOURCE = "kucoin:POL-USDT:public-asks"
CONTRACTS = frozenset((PAIR.base, PAIR.quote, PAIR.pool, ROUTER, FACTORY))


class PublicPOL:
    """Observe ask-side depth for the maximum gas expenditure, never submit POL.

    This is a conservative mark on the observed book, not a guaranteed future
    exchange rate or an actual fiat settlement. Missing depth/age fails closed.
    """
    def __init__(self, client, cap):
        if getattr(client.rest,"credentials",None) is not None or not _money(cap) or not cap:
            raise ValueError("Credential-free POL mark and explicit cap required")
        self.client,self.cap=client,cap
        self._mark=None
        self._lock=Lock()

    def refresh(self):
        try:
            meta=self.client.symbol("POL-USDT",refresh=True)
            book=self.client.snapshot("POL-USDT",refresh=True)
            with localcontext() as ctx:
                ctx.prec=100
                remaining=self.cap
                rate=None
                for price,size in book.asks:
                    if price % meta.price_step or size % meta.base_step:
                        raise ValueError("Invalid POL book increments")
                    remaining-=size
                    if remaining <= 0:
                        rate=price
                        break
                now=self.client.clock()
                age=max(0,self.client.wall()-book.exchange_ms/1000)
                expires=min(book.expires,now+15-age)
                if rate is None or not now<expires:
                    raise ValueError("Stale or shallow POL book")
                mark=FeeValue("POL",rate,POL_SOURCE,min(book.received,now-age),expires,"bounded",True)
        except Exception:
            mark=None
        with self._lock:self._mark=mark
        return mark is not None

    def get(self):
        with self._lock:mark=self._mark
        if mark is None or not _fresh(mark.observed,mark.expires,self.client.clock()):
            raise ValueError("Fresh POL depth valuation unavailable")
        return mark

    def run(self,stop):
        while not stop.is_set():
            start=self.client.clock()
            self.refresh()
            stop.wait(max(0,15-(self.client.clock()-start)))


class ObservedRate:
    """Authenticated read evidence; does not infer actual debit/tax/discount rules."""
    def __init__(self,client,uid,*,validity=60):
        if getattr(client.rest,"credentials",None) is None:
            raise ValueError("Authenticated fee reader required")
        self.client,self.uid,self.validity=client,uid,validity
        self._value=None
        self._lock=Lock()

    def refresh(self):
        try:
            start=self.client.clock()
            rows=self.client.rest.request("fees","ORBS-USDT")
            if not isinstance(rows,list) or len(rows)!=1 or not isinstance(rows[0],dict) or rows[0].get("symbol")!="ORBS-USDT":
                raise ValueError("Invalid ORBS fee response")
            row=rows[0]
            rate=number(row.get("takerFeeRate"),zero=True)
            maker=number(row.get("makerFeeRate"),zero=True)
            if (rate>=1 or maker>=1 or any(number(row.get(side+"TaxRate","0"),zero=True)
                    for side in ("buy","sell")) or not self.client.clock()<start+self.validity):
                raise ValueError("Unsupported fee or explicitly reported tax")
            value=(rate,start,start+self.validity)
        except Exception:
            value=None
        with self._lock:self._value=value
        return value is not None

    def get(self):
        with self._lock:value=self._value
        if value is None or not _fresh(value[1],value[2],self.client.clock()):
            raise ValueError("Fresh authenticated ORBS fee unavailable")
        return value

    def run(self,stop):
        while not stop.is_set():
            start=self.client.clock()
            self.refresh()
            stop.wait(max(0,15-(self.client.clock()-start)))


class Qualification:
    """Schema 2 is a separately reviewed static record; no live mark stored in it.

    A read-only recovery can open an expired record to recover exact existing
    identities; expiration can never authorize a new financial action.
    """
    def __init__(self,path,uid,wallet,*,owner=0,wall=time,clock=monotonic,
                 market_mark,actual_rate,code_hashes):
        self.path,self.uid,self.wallet,self.owner=path,uid,address(wallet),owner
        self.wall,self.clock=wall,clock
        self.market_mark,self.actual_rate,self.code_hashes=market_mark,actual_rate,code_hashes
        self.record=self._read()
        self.rate=self._fee_record(self.record)
        self.revision=self.record["review"]

    def _read(self):
        raw=read_config(self.path,owner=self.owner,private=True)
        if (set(raw)!={"schema","review","account","wallet","chain","base","quote","pool","router",
                      "token_valid_until","fee","pol_source","code_hashes"} or raw["schema"]!=2
                or not isinstance(raw["review"],str) or not re.fullmatch(r"[a-f0-9]{40,64}",raw["review"])
                or raw["account"]!=self.uid or raw["wallet"]!=self.wallet or raw["chain"]!=CHAIN_ID
                or (raw["base"],raw["quote"],raw["pool"],raw["router"])!=(PAIR.base,PAIR.quote,PAIR.pool,ROUTER)
                or raw["pol_source"]!=POL_SOURCE or set(raw["code_hashes"])!=CONTRACTS
                or any(not isinstance(v,str) or not re.fullmatch(r"[a-f0-9]{64}",v) for v in raw["code_hashes"].values())
                or type(raw["token_valid_until"]) not in (int,float) or not 0<raw["token_valid_until"]<=self.wall()+86400*30):
            raise ValueError("Missing or invalid reviewed Polygon qualification")
        if getattr(self,"record",raw)!=raw:
            raise ValueError("Reviewed qualification changed; stop and review")
        return raw

    @staticmethod
    def _fee_record(raw):
        item=raw["fee"]
        if (set(item)!={"rate","currency","observed_at","expires_at","ceiling_rounding","tax_free","discount_accounted"}
                or item["currency"]!="USDT" or any(item[k] is not True for k in ("ceiling_rounding","tax_free","discount_accounted"))
                or not isinstance(item["rate"],str)):
            raise ValueError("Only reviewed tax-free USDT ORBS fee policy is supported")
        rate=number(item["rate"],zero=True)
        if rate>=1:raise ValueError("Invalid reviewed fee rate")
        return rate

    def _times(self,item,maximum):
        observed,expires=item["observed_at"],item["expires_at"]
        now=self.wall()
        if not _fresh(observed,expires,now) or expires-observed>maximum:
            raise ValueError("Stale reviewed fee evidence")
        mono=self.clock()
        return mono+observed-now, mono+expires-now

    def fee(self,symbol,side):
        if symbol!="ORBS-USDT" or side not in ("buy","sell"):raise ValueError("Invalid reviewed market")
        raw=self._read()
        item=raw["fee"]
        rate=self._fee_record(raw)
        observed,expires=self._times(item,86400)
        actual,seen,until=self.actual_rate()
        if actual!=rate or not _fresh(seen,until,self.clock()):
            raise ValueError("Authenticated ORBS fee differs or is stale")
        return AccountFees(self.uid,symbol,side,FeePolicy("quote"),rate,max(observed,seen),min(expires,until),True,True,True,True)

    def pol(self,resource,quote):
        self._read()
        mark=self.market_mark()
        if (not isinstance(mark,FeeValue) or mark.asset!="POL" or mark.source!=POL_SOURCE
                or mark.quality!="bounded" or not _fresh(mark.observed,mark.expires,self.clock())):
            raise ValueError("Invalid independent POL depth valuation")
        return mark

    def token_current(self,q,wallet):
        """Cheap static review/expiry check at the final write boundary."""
        try:return address(wallet)==self.wallet and self.wall()<self._read()["token_valid_until"]
        except Exception:return False

    def token(self,q,wallet):
        try:
            raw=self._read()
            return (self.token_current(q,wallet)
                    and self.code_hashes(hex(q.block))==raw["code_hashes"]
                    and self.code_hashes("latest")==raw["code_hashes"])
        except Exception:return False

    def ready(self):
        try:
            raw=self._read()
            return (self.wall()<raw["token_valid_until"] and bool(self.fee("ORBS-USDT","buy"))
                    and bool(self.pol(None,None)) and self.code_hashes("latest")==raw["code_hashes"])
        except Exception:return False
