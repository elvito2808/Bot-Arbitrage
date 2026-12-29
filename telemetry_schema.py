"""Public observation contract. No engine imports, arbitrary text or secret fields."""
from decimal import Decimal, localcontext
import math
import re
from control_protocol import UNITS, NETSWAP

CHAIN_IDS=dict(zip(UNITS,(1088,25,137,42220)))
VENUES=("RPC","KuCoin","Telegram")
EVENTS={
    "starting":("INFO","Worker starting"),"stopped":("INFO","Worker stopped"),
    "config":("INFO","Configuration applied"),"quote":("INFO","DEX quote observed"),
    "quote_failed":("WARNING","DEX quote unavailable"),"disabled":("INFO","Quote collection disabled"),
    "rpc_ok":("INFO","RPC read completed"),"rpc_failed":("WARNING","RPC read unavailable"),
    "cex_ok":("INFO","KuCoin engine read completed"),"cex_failed":("WARNING","KuCoin engine read unavailable"),
    "cycle_ok":("INFO","Quote cycle completed"),"cycle_failed":("ERROR","Cycle stage failed"),
    "cycle_skipped":("INFO","Cycle skipped"),"cycle_disabled":("INFO","Cycle disabled"),
    "cache_publish_failed":("ERROR","KuCoin price cache publication failed"),
    "cache_unavailable":("WARNING","KuCoin price frame unavailable or expired"),
    "cex_price_failed":("WARNING","KuCoin market read succeeded but usable depth price unavailable"),
    "startup_failed":("ERROR","Service startup failed"),"service_failed":("ERROR","Service error reported"),
    "balance_ok":("INFO","Balance refresh completed"),"balance_failed":("WARNING","Balance refresh unavailable"),
    "execution_ok":("INFO","Execution outcome reported"),"execution_failed":("ERROR","Execution requires attention"),
    "recovery_ok":("INFO","Journal observation completed"),"recovery_failed":("ERROR","Journal observation unavailable"),
    "liquidity_ok":("INFO","Liquidity observation completed"),"liquidity_failed":("WARNING","Liquidity observation unavailable"),
    "preflight_ok":("INFO","Preflight completed"),"preflight_failed":("WARNING","Preflight unavailable"),
    "price_ok":("INFO","Pricing completed"),"price_failed":("WARNING","Pricing unavailable"),
    "configuration_ok":("INFO","Configuration reload completed"),"configuration_failed":("WARNING","Configuration reload unavailable"),
}
STATUSES=("success","failed","disabled","unknown","stale")
PROJECTION_REASONS=("observed","worker_stopped","missing_snapshot","snapshot_access","invalid_snapshot","invocation_mismatch","configuration_mismatch","snapshot_time","state_changed")
HEX32=re.compile(r"[a-f0-9]{32}")
HEX64=re.compile(r"[a-f0-9]{64}")
BLOCK_HASH=re.compile(r"0x[a-fA-F0-9]{64}")
SYMBOL=re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,19}")
NUMBER=re.compile(r"[0-9]{1,100}(?:\.[0-9]{1,100})?(?:[eE][+-]?[0-9]{1,3})?")
QUOTE_KEYS={"venue","base","quote","amount","buy_price","sell_price","buy_cost","sell_revenue",
            "reserve_base","reserve_quote","fee_bps","block","block_hash","observed_at","expires_at",
            "latency_ms","router"}
HEALTH_KEYS={"venue","status","at","latency_ms","chain_id","block","reason","source"}
REASONS=("read_ok","read_failed","quote_failed","disabled","wrong_chain","probe_failed","rate_limited","timeout","transport_failed","invalid_response","pricing_failed","unknown")
SOURCES=("engine_read","quote_cycle","provider_probe","telegram_poll","price_producer")
ROUTERS=("matched","reserve_calculation","not_applicable")


def finite(x,maximum=10**12):
    return type(x) in (int,float) and math.isfinite(x) and 0<=x<=maximum


def integer(x,maximum=2**53-1):
    return type(x) is int and 0<=x<=maximum


def number(x):
    if not isinstance(x,str) or len(x)>110 or not NUMBER.fullmatch(x):
        raise ValueError("Invalid public decimal")
    value=Decimal(x)
    if not value.is_finite() or not 0<=value<=Decimal("1e100"):
        raise ValueError("Invalid public decimal")
    return x


def quote(row):
    if not isinstance(row,dict) or set(row)!=QUOTE_KEYS or row["venue"] not in ("DEX","KuCoin") or row["router"] not in ROUTERS:
        raise ValueError("Invalid quote shape")
    for key in ("base","quote"):
        if not isinstance(row[key],str) or not SYMBOL.fullmatch(row[key]):raise ValueError("Invalid market")
    number(row["amount"])
    if Decimal(row["amount"])<=0:raise ValueError("Invalid amount")
    for k in ("buy_price","sell_price","buy_cost","sell_revenue","reserve_base","reserve_quote"):
        if row[k] is not None:number(row[k])
    if row["buy_price"] is None and row["sell_price"] is None:raise ValueError("Missing quote")
    if row["venue"]=="DEX":
        if any(row[k] is None for k in ("buy_price","sell_price","buy_cost","sell_revenue","reserve_base","reserve_quote","fee_bps","block","block_hash")):raise ValueError("Incomplete DEX quote")
    else:
        if any(row[k] is not None for k in ("reserve_base","reserve_quote","fee_bps","block","block_hash")) or row["router"]!="not_applicable":raise ValueError("Invalid KuCoin fields")
    if row["fee_bps"] is not None and not integer(row["fee_bps"],10000):raise ValueError("Invalid fee")
    if row["block"] is not None and not integer(row["block"]):raise ValueError("Invalid block")
    if row["block_hash"] is not None and (not isinstance(row["block_hash"],str) or not BLOCK_HASH.fullmatch(row["block_hash"])):raise ValueError("Invalid block hash")
    if not finite(row["observed_at"]) or not finite(row["expires_at"]) or not 0<row["expires_at"]-row["observed_at"]<=86400:raise ValueError("Invalid quote time")
    if row["latency_ms"] is not None and not finite(row["latency_ms"],3600000):raise ValueError("Invalid quote duration")
    return dict(row)


EVENT_DETAIL={"route":("METIS","METIS/m.USDC","ORBS/USDC.e","METIS-USDT","ORBS-USDT","WCRO/USDC","CELO/mcUSD"),
              "stage":("dex_quote","kucoin_price","kucoin_read","kucoin_metadata","kucoin_depth","pricing","balance","execution","recovery","cycle","configuration","publish"),
              "detail":("timeout","rate_limited","dns","tls","transport_failed","invalid_response","no_usable_price","insufficient_depth","insufficient_balance","allowance","fee_cap","stale_quote","wrong_chain","router_mismatch","zero_liquidity","reorganized","simulation_failed","invalid_data","arithmetic","storage","unavailable","runtime","unknown"),
              "outcome":("OBSERVED","SKIP","DISABLED","ERROR","PENDING","RETRY_WAIT","UNKNOWN","INCOMPLETE","filled_dry_run","COMPLETE","FIRST_FAILED","ABORTED","FAILED","INCOMPLETE_FINAL","BUSY","INSUFFICIENT","STALE","DISARMED","BELOW_THRESHOLD","BLOCKED","PAUSED")}


def event(row):
    if not isinstance(row,dict) or not {"id","at","code","block"}<=set(row)<={"id","at","code","block","cycle","duration_ms",*EVENT_DETAIL} or not isinstance(row["id"],str) or not HEX32.fullmatch(row["id"]) or not finite(row["at"]) or row["code"] not in EVENTS:
        raise ValueError("Invalid event")
    if row["block"] is not None and not integer(row["block"]):raise ValueError("Invalid event block")
    for k,allowed in EVENT_DETAIL.items():
        if k in row and row[k] not in allowed:raise ValueError("Invalid event detail")
    if "cycle" in row and not integer(row["cycle"]):raise ValueError("Invalid cycle")
    if "duration_ms" in row and not finite(row["duration_ms"],3600000):raise ValueError("Invalid event duration")
    return dict(row)


def health(row):
    if not isinstance(row,dict) or set(row)!=HEALTH_KEYS or row["venue"] not in VENUES or row["status"] not in STATUSES or row["reason"] not in REASONS or row["source"] not in SOURCES:
        raise ValueError("Invalid health observation")
    if not finite(row["at"]):raise ValueError("Invalid observation time")
    if row["latency_ms"] is not None and not finite(row["latency_ms"],3600000):raise ValueError("Invalid duration")
    for k in ("block","chain_id"):
        if row[k] is not None and not integer(row[k]):raise ValueError("Invalid chain observation")
    return dict(row)


def observation(venue,status,at,*,latency_ms=None,chain_id=None,block=None,reason="read_ok",source="engine_read"):
    return health(dict(venue=venue,status=status,at=at,latency_ms=latency_ms,chain_id=chain_id,
                       block=block,reason=reason,source=source))


def with_deviation(row):
    """Display-only execution-price deviation from reserve spot, including pool fee.
    This does not calculate a quote or participate in admission.
    """
    q=quote(row)
    buy=sell=None
    if q["venue"]=="DEX":
        with localcontext() as ctx:
            ctx.prec=80
            reserve_base,reserve_quote=Decimal(q["reserve_base"]),Decimal(q["reserve_quote"])
            if reserve_base>0 and reserve_quote>0:
                spot=reserve_quote/reserve_base
                b=(Decimal(q["buy_price"])/spot-1)*100
                s=(1-Decimal(q["sell_price"])/spot)*100
                if 0<=b<=Decimal("1e100"):buy=format(b,".6f")
                if 0<=s<=Decimal("1e100"):sell=format(s,".6f")
    return q|{"buy_deviation_pct":buy,"sell_deviation_pct":sell}
