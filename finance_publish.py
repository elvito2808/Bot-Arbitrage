"""Capture existing engine decisions and balance reads; never order, query or veto."""
from decimal import Decimal
import time
from uuid import uuid4
import telemetry_writer as telemetry
from finance_schema import market, money, balance_frame, opportunity, ASSETS


def clear(route=None):
    if telemetry._sink:telemetry.send("opportunities_clear",route)


def clear_balance():
    if telemetry._sink:telemetry.send("balance_clear",None)


def balance(mode,inventory,*,interval,reserve,exchange=None):
    if not telemetry._sink:return
    try:
        rows=[]
        for venue,assets in inventory.items():
            for asset,value in assets.items():
                if venue in ASSETS and asset in ASSETS[venue]:
                    rows.append(dict(venue=venue,asset=asset,available=money(value),held=None,
                        protected=money(reserve) if (venue,asset)==("NetSwap","METIS") and reserve is not None else None,
                        reserve_low=Decimal(value)<Decimal(reserve) if (venue,asset)==("NetSwap","METIS") and reserve is not None else None))
        if exchange is not None:
            for asset,position in exchange.items():
                if asset in ASSETS["KuCoin"]:
                    rows.append(dict(venue="KuCoin",asset=asset,available=money(position.available),held=money(position.held),protected=None,reserve_low=None))
        now=time.time()
        telemetry.send("balance",balance_frame(dict(id=uuid4().hex,mode=mode,at=now,expires_at=now+interval,rows=rows)))
    except Exception:pass


def real_balance(values,exchange,interval,reserve):
    if not telemetry._sink:return
    try:
        wallet={}
        for resource,value in values.items():
            if resource.venue=="NETSWAP":
                asset={"METIS":"METIS","M.USDT":"m.USDT","M.USDC":"m.USDC"}.get(resource.asset)
                if asset:wallet[asset]=value
        balance("Normal",{"NetSwap":wallet},interval=interval,reserve=reserve,exchange=exchange)
    except Exception:pass


def update(route,side,decision,funding=None):
    if not telemetry._sink:return
    try:telemetry.send("opportunity_update",(market(route),side,decision,funding))
    except Exception:pass


def publish(route,side,amount,threshold,expiry,clock,**values):
    if not telemetry._sink:return
    try:
        delta=expiry-clock()
        if not 0<delta<=86400:return
        now=time.time()
        row=dict(route=market(route),side=side,at=now,expires_at=now+delta,amount=money(amount),
            threshold=money(threshold),estimate=None,decision="quote_unavailable",funding="unknown",
            dex_price=None,cex_price=None,buy_total=None,sell_total=None,dex_cost=None,cex_cost=None,dex_floor=None,cex_floor=None,gross_spread=None)
        for k,v in values.items():
            row[k]=v if k in ("decision","funding") or v is None else money(v)
        telemetry.send("opportunity",opportunity(row))
    except Exception:pass


def paper(route,side,buy,sell,result,threshold,clock,expires=None):
    if not telemetry._sink:return
    try:
        dex,cex=(buy,sell) if side=="buy" else (sell,buy)
        decision=("quote_unavailable" if result.estimated_profit is None else "below_threshold" if not result.estimated_above_threshold
            else "candidate" if result.funding=="sufficient" else "insufficient_funds" if result.funding=="insufficient" else "funding_unknown")
        publish(route,side,buy.target,threshold,min(buy.expires,sell.expires,expires if expires is not None else float("inf")),clock,
            estimate=result.estimated_profit,decision=decision,funding=result.funding,
            dex_price=dex.gross/dex.target,cex_price=cex.gross/cex.target,buy_total=buy.gross,sell_total=sell.gross,
            dex_cost=dex.observed_cost,cex_cost=cex.observed_cost,gross_spread=sell.gross-buy.gross)
    except Exception:pass


def normal(route,side,policy,first,second,estimate,clock):
    if not telemetry._sink:return
    try:
        publish(route,side,policy.amount,policy.threshold,min(first.expires,second.expires),clock,
                estimate=estimate,decision="below_threshold" if estimate<=policy.threshold else "candidate",
                dex_price=first.display_price,cex_price=second.display_price,dex_floor=first.cash_floor,cex_floor=second.cash_floor)
    except Exception:pass
