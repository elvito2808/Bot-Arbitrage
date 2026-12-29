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
    "cycle_report":("INFO","Arbitrage cycle report"),"cycle_ok":("INFO","Quote cycle completed"),"cycle_failed":("ERROR","Cycle stage failed"),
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
FINAL_KEYS={"basis","buy_price","sell_price","buy_cost","sell_revenue"}
FINAL_BASES=("netswap_owner_cost","quickswap_fixed_network","kucoin_fee")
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
    if not isinstance(row,dict) or not QUOTE_KEYS<=set(row)<=QUOTE_KEYS|{"final"} or row["venue"] not in ("DEX","KuCoin") or row["router"] not in ROUTERS:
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
    final=row.get("final")
    if final is not None:
        if not isinstance(final,dict) or set(final)!=FINAL_KEYS or final["basis"] not in FINAL_BASES:raise ValueError("Invalid final quote")
        expected="kucoin_fee" if row["venue"]=="KuCoin" else "quickswap_fixed_network" if row["base"]=="ORBS" else "netswap_owner_cost" if row["base"]=="METIS" else None
        if final["basis"]!=expected:raise ValueError("Invalid final quote basis")
        for side,price,total in (("buy","buy_price","buy_cost"),("sell","sell_price","sell_revenue")):
            if final[price] is None or final[total] is None:
                if final[price] is not None or final[total] is not None:raise ValueError("Incomplete final price")
                continue
            number(final[price]);number(final[total])
            if row[price] is None or row[total] is None:raise ValueError("Missing gross quote")
            if side=="buy" and Decimal(final[total])<Decimal(row[total]) or side=="sell" and Decimal(final[total])>Decimal(row[total]):raise ValueError("Invalid final cost")
    return dict(row)


EVENT_DETAIL={"route":("METIS","METIS/m.USDC","ORBS/USDC.e","METIS-USDT","ORBS-USDT","WCRO/USDC","CELO/mcUSD"),
              "stage":("dex_quote","kucoin_price","kucoin_read","kucoin_metadata","kucoin_depth","pricing","balance","execution","recovery","cycle","configuration","publish"),
              "detail":("timeout","rate_limited","dns","tls","transport_failed","invalid_response","no_usable_price","insufficient_depth","insufficient_balance","allowance","fee_cap","stale_quote","wrong_chain","router_mismatch","zero_liquidity","reorganized","simulation_failed","invalid_data","arithmetic","storage","unavailable","runtime","unknown"),
              "outcome":("OBSERVED","SKIP","DISABLED","ERROR","PENDING","RETRY_WAIT","UNKNOWN","INCOMPLETE","filled_dry_run","COMPLETE","FIRST_FAILED","ABORTED","FAILED","INCOMPLETE_FINAL","BUSY","INSUFFICIENT","STALE","DISARMED","BELOW_THRESHOLD","BLOCKED","PAUSED")}


# Only messages produced by the approved cycle formatters are accepted.
# No raw log text, traceback, wallet, provider URL, credentials or arbitrary
# strings may cross the public telemetry boundary.
_CYCLE_NUMBER=r"(?:-?[0-9]{1,30}(?:\.[0-9]{1,18})?|unavailable)"
_CYCLE_PRICE=rf"Sell={_CYCLE_NUMBER}, Buy={_CYCLE_NUMBER}"
_CYCLE_PAIR=r"(?:Metis_m\.USDT|Metis_m\.USDC|Orbs_USDC\.e)"
_CYCLE_DIRECTION=r"(?:Sell Netswap, Buy KuCoin|Buy Netswap, Sell KuCoin|Sell Quickswap , Buy KuCoin|Buy Quickswap, Sell KuCoin)"
_CYCLE_ASSET=r"(?:USDT|m\.USDT|m\.USDC|USDC\.e)"
_CYCLE_LINES=tuple(re.compile(x) for x in (
    r"Starting arbitrage check cycle",
    rf"Netswap Metis_m\.US(?:DT|DC) prices: (?:{_CYCLE_PRICE}|disabled)",
    rf"Quickswap Orbs_USDC\.e prices: {_CYCLE_PRICE}",
    rf"KuCoin Metis/USDT prices(?: \(Metis_m\.US(?:DT|DC), size={_CYCLE_NUMBER}\))?: {_CYCLE_PRICE}",
    rf"KuCoin Orbs/USDT prices: {_CYCLE_PRICE}",
    rf"{_CYCLE_DIRECTION} for {_CYCLE_PAIR}: (?:unavailable|Total Cost {_CYCLE_ASSET}={_CYCLE_NUMBER}, {_CYCLE_ASSET}={_CYCLE_NUMBER}, Profit={_CYCLE_NUMBER})",
    rf"Eligible opportunity: {_CYCLE_PAIR}, (?:Buy|Sell) (?:Netswap|Quickswap)",
    rf"Arbitrage skipped: {_CYCLE_PAIR}, (?:Buy|Sell) (?:Netswap|Quickswap): (?:Insufficient balance|Opportunity not admitted)",
    r"No Arbitrage",
    r"Arbitrage check incomplete",
    r"KuCoin status=(?:no_current_valid_frame|cache_write_failed|rate_limited|read_timeout|out_of_order_snapshot|stale_or_future_snapshot|stale_snapshot|insufficient_depth_at_limit|insufficient_full_volume_depth|depth_increment_mismatch|requested_size_outside_limits|order_value_below_minimum|symbol_metadata_unavailable|invalid_symbol_size_bounds|invalid_snapshot_timestamp|invalid_snapshot_sequence|crossed_orderbook|invalid_depth_order|invalid_depth_rows|invalid_decimal|invalid_precision|public_rest_failed|invalid_fee_economics|arithmetic_error|validation_failed|expired_or_future_frame|cache_frame_rejected)",
    rf"Arbitrage check incomplete \(Outcome=(?:{'|'.join(EVENT_DETAIL['outcome'])}), stage=(?:{'|'.join(EVENT_DETAIL['stage'])})\)",
    rf"Arbitrage outcome: (?:{'|'.join(EVENT_DETAIL['outcome'])}) \(stage=(?:{'|'.join(EVENT_DETAIL['stage'])})\)",
))


def cycle_lines(lines):
    if (not isinstance(lines,list) or not 1<=len(lines)<=16 or
        any(not isinstance(line,str) or len(line)>250 or not any(p.fullmatch(line) for p in _CYCLE_LINES) for line in lines)
        or sum(map(len,lines))>1800 or lines[0]!="Starting arbitrage check cycle"):
        raise ValueError("Invalid public cycle report")
    return list(lines)


def event(row):
    if not isinstance(row,dict) or not {"id","at","code","block"}<=set(row)<={"id","at","code","block","cycle","duration_ms","lines",*EVENT_DETAIL} or not isinstance(row["id"],str) or not HEX32.fullmatch(row["id"]) or not finite(row["at"]) or row["code"] not in EVENTS:
        raise ValueError("Invalid event")
    if row["block"] is not None and not integer(row["block"]):raise ValueError("Invalid event block")
    for k,allowed in EVENT_DETAIL.items():
        if k in row and row[k] not in allowed:raise ValueError("Invalid event detail")
    if "cycle" in row and not integer(row["cycle"]):raise ValueError("Invalid cycle")
    if "duration_ms" in row and not finite(row["duration_ms"],3600000):raise ValueError("Invalid event duration")
    if row["code"]=="cycle_report":cycle_lines(row.get("lines"))
    elif "lines" in row:raise ValueError("Unexpected cycle lines")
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
