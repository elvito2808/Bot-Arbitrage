"""Fixed ORBS DEX plan/settlement interface for the shared coordinator."""
from dataclasses import replace
from decimal import Decimal
from time import monotonic

from eth_account import Account
from web3 import Web3

from arbitrage import _fresh
from balance_manager import Resource, Requirement
from config import address
from execution_model import Plan, PreparedAction, Actual, FeeValue, ZERO
from network_read import read_budget
from rpc import RpcError, quantity
from .config import PAIR, CHAIN_ID
from .execution import Settings, balances
from .proof import validate_proof
from .receipt import finalized
from owner_pricing import QUICKSWAP_NETWORK_USDT


class QuickSwapExecution:
    name = "QuickSwap"

    def __init__(self,dex,wallet,settings,writer,load_key,valuation,token_evidence,may_sign,may_send,*,clock=monotonic,token_current=None,owner_fixed=False):
        if (dex.pair!=PAIR or not isinstance(settings,Settings) or settings.quote_validity!=dex.validity
                or type(owner_fixed) is not bool
                or not all(callable(v) for v in (load_key,token_evidence,may_sign,may_send))
                or (valuation is not None if owner_fixed else not callable(valuation))):
            raise ValueError("QuickSwap requires explicit fixed-pair execution evidence")
        self.dex,self.wallet,self.settings=dex,address(wallet),settings
        self.writer,self.load_key,self.valuation,self.token_evidence=writer,load_key,valuation,token_evidence
        self.may_sign,self.may_send,self.clock=may_sign,may_send,clock
        self.token_current=token_evidence if token_current is None else token_current
        self.owner_fixed=owner_fixed
        self.base=Resource(self.name,self.wallet,"POLYGON-137","ORBS")
        self.stable=Resource(self.name,self.wallet,"POLYGON-137","USDC.e")
        self.native=Resource(self.name,self.wallet,"POLYGON-137","POL")

    def observe(self,frame=None):
        return self.dex.observe_market()

    def available(self):
        b=balances(self.dex,self.wallet)
        return {self.base:Decimal(b.base)/10**PAIR.base_decimals,
                self.stable:Decimal(b.stable)/10**PAIR.quote_decimals,
                self.native:Decimal(b.native)/10**18}

    def plan(self,side,net,*,quote=None):
        q=quote if quote is not None else self.observe()
        s=self.settings
        if (side not in ("buy","sell") or net!=Decimal(PAIR.amount)/10**PAIR.base_decimals
                or q.amount!=PAIR.amount or self.token_evidence(q,self.wallet) is not True):
            raise RpcError("verified Polygon token behaviour and exact volume required")
        valuation=None if self.owner_fixed else self.valuation(self.native,q)
        if not self.owner_fixed and (not isinstance(valuation,FeeValue) or valuation.asset!="POL" or not _fresh(
                valuation.observed,valuation.expires,self.clock())):
            raise RpcError("explicit fresh independent POL valuation required")
        tx=self.dex._prepare(side.upper(),self.wallet,q,bps=s.slippage_bps,ttl=s.deadline,
                             gas_multiplier=s.gas_multiplier,fee_cap=s.fee_cap,reserve=s.reserve)
        maximum=tx["gas"]*tx["maxFeePerGas"]
        limit=q.buy*(10000+s.slippage_bps)//10000 if side=="buy" else (q.sell*(10000-s.slippage_bps)+9999)//10000
        stable=Decimal(limit)/10**PAIR.quote_decimals
        gas=Decimal(maximum)/10**18
        quote_expiry=self.clock()+q.expires-self.dex.clock()
        expires=min(quote_expiry,valuation.expires) if valuation else quote_expiry
        cost=gas*valuation.maximum_rate if valuation else QUICKSWAP_NETWORK_USDT
        def mark_current():
            if self.owner_fixed:return True
            try:return self.valuation(self.native,q)==valuation
            except Exception:return False

        def current():
            self.dex._check(q)
            return (self.token_evidence(q,self.wallet) is True and mark_current() and self.clock()<expires and self.dex.clock()<q.timestamp+s.deadline
                    and quantity(self.dex.rpc("eth_chainId"))==CHAIN_ID
                    and quantity(self.dex.rpc("eth_getTransactionCount",self.wallet,"pending"))==tx["nonce"]
                    and self.clock()<expires)

        def prepare():
            if self.may_sign() is not True or not current():
                raise RpcError("QuickSwap shared signing disabled")
            try:
                account=Account.from_key(self.load_key())
                if address(account.address)!=self.wallet:
                    raise ValueError
                signed=account.sign_transaction(tx.copy())
                raw=bytes(signed.raw_transaction)
                identity=Web3.to_hex(Web3.keccak(raw))
                if identity!=Web3.to_hex(signed.hash) or address(Account.recover_transaction(raw))!=self.wallet:
                    raise ValueError
            except Exception:
                raise RpcError("QuickSwap signing failed") from None
            proof={"wallet":self.wallet,"chain":CHAIN_ID,"nonce":tx["nonce"],"signed_hash":identity,
                   "nonce_block":q.anchor,"transaction":tx.copy(),"maximum":maximum,"side":side,
                   "amount":q.amount,"limit":limit,"valuation":valuation.record() if valuation else None}
            if self.owner_fixed:proof["owner_cost"]=str(QUICKSWAP_NETWORK_USDT)
            validate_proof(identity,proof)
            def send():
                if self.may_send() is not True or not current():
                    raise RpcError("QuickSwap shared submission disabled")
                returned=self.writer.submit(raw,before_send=lambda: self.token_current(q,self.wallet) is True and
                    mark_current() and self.may_send() is True and self.clock()<expires and self.dex.clock()<q.timestamp+s.deadline)
                if returned!=identity:
                    raise RpcError("QuickSwap submission outcome unknown")
            return PreparedAction(identity,proof,send)
        requirements=(Requirement(self.native,ZERO,gas,Decimal(s.reserve)/10**18),
                      Requirement(self.stable if side=="buy" else self.base,stable if side=="buy" else net,ZERO,ZERO))
        return Plan("swap",net,(-stable if side=="buy" else stable)-cost,
                    requirements,expires,current,prepare,(self.native,self.base,self.stable),
                    display_price=q.buy_price if side=="buy" else q.sell_price)

    def reconcile(self,identity,proof,timeout):
        tx,wallet,valuation=validate_proof(identity,proof)
        if wallet!=self.wallet:
            return None
        with read_budget(timeout):
            result=finalized(self.dex.rpc,identity,tx,sender=wallet)
        if result is None:
            return None
        base=Decimal(result.base_atoms)/10**PAIR.base_decimals
        cash=Decimal(result.quote_atoms)/10**PAIR.quote_decimals
        fee=Decimal(result.fee_wei)/10**18
        if not 0<result.fee_wei<=proof["maximum"]:
            return None
        buy=proof["side"]=="buy"
        debits=[(self.native,fee)]
        credits=[]
        if result.success:
            debits.append((self.stable,cash) if buy else (self.base,base))
            credits.append((self.base,base) if buy else (self.stable,cash))
        return Actual("success" if result.success else "failed",base,-cash if buy else cash,
                      fee*valuation.maximum_rate if valuation else ZERO,tuple(debits),(("POL",fee),),identity,tuple(credits),valuation)
