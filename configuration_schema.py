"""Public, typed F03 configuration contract. No engine, filesystem or secrets."""
from decimal import Decimal
import re
from control_protocol import NETSWAP, QUICKSWAP, UNITS

GENERAL = "general"
SCOPES = (GENERAL, *UNITS)
PEERS = tuple(w for w in UNITS if w != NETSWAP)
CONFIG_OPS = ("config_get", "config_save", "config_restore", "config_version", "config_backup")
CONFIG_RESULTS = ("success", "denied", "busy", "unverified", "unavailable", "invalid")
HEX = re.compile(r"[0-9a-f]{64}")
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
DECIMAL = re.compile(r"[0-9]{1,39}(?:\.[0-9]{1,36})?")
SYMBOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,19}")

# A field belongs to exactly one scope. Null on peer timing means inherit
# general defaults; no global overrides of NetSwap execution/risk policy.
def field(key, label, kind, unit="", *, minimum=None, maximum=None, choices=None,
          inherit=False, editable=True, group="Runtime"):
    result = dict(key=key,label=label,kind=kind,unit=unit,inherit=inherit,
                  editable=editable,group=group)
    if minimum is not None: result["min"] = minimum
    if maximum is not None: result["max"] = maximum
    if choices is not None: result["choices"] = choices
    return result


PEER_TIMING_FIELDS = (
    field("interval","Quote interval","integer","s",minimum=1,maximum=300),
    field("retry","Retry delay","integer","s",minimum=1,maximum=300),
    field("budget","Read budget","integer","s",minimum=1,maximum=300),
    field("validity","Quote validity","integer","s",minimum=1,maximum=60),
    field("timeout","RPC request timeout","integer","s",minimum=1,maximum=60),
    field("ipv4","Prefer IPv4","boolean"),
    field("log_level","Log level","choice",choices=["INFO","DEBUG"]),
)
PEER_TIMING_DEFAULT = dict(interval=5,retry=5,budget=15,validity=10,timeout=5,ipv4=True,log_level="INFO")
SHARED_DEFAULT = dict(shared_execution=False,kucoin_validity=15)
GENERAL_DEFAULT = PEER_TIMING_DEFAULT | SHARED_DEFAULT
GENERAL_FIELDS = (*PEER_TIMING_FIELDS,
    field("shared_execution","Shared NetSwap / QuickSwap service","boolean",group="Shared execution"),
    field("kucoin_validity","Shared KuCoin price validity","integer","s",minimum=1,maximum=60,group="Shared execution"))
# Zero means not configured for risk values; fixed USDT cost is owner policy.
QUICK_DEFAULT = dict(qs_profit_threshold="0",qs_fee_cap="0",qs_reserve="0",
    qs_balance_interval=1800,qs_liquidity_interval=300,qs_deadline=30,qs_receipt_timeout=30,
    qs_slippage_bps=1,qs_gas_multiplier=2,qs_max_attempts=2)
QUICK_FIELDS = (
    field("qs_profit_threshold","Minimum profit (0 = not configured)","decimal","USDT",group="Shared execution"),
    field("qs_fee_cap","Maximum fee (0 = not configured)","decimal","POL",group="Shared execution"),
    field("qs_reserve","Protected native reserve","decimal","POL",group="Shared execution"),
    *tuple(field(k,l,"integer","s",minimum=1,maximum=86400,group="Shared timing") for k,l in
           (("qs_balance_interval","Balance refresh"),("qs_liquidity_interval","Liquidity refresh"),
            ("qs_deadline","Swap deadline"),("qs_receipt_timeout","DEX receipt timeout"))),
    field("qs_slippage_bps","DEX slippage","integer","bps",minimum=0,maximum=9999,group="Shared execution"),
    field("qs_gas_multiplier","Gas multiplier","integer",minimum=1,maximum=10,group="Shared execution"),
    field("qs_max_attempts","DEX attempts","integer",minimum=1,maximum=2,group="Shared execution"),
)
def upgrade_public(scope,values):
    """Only legacy saved shapes are upgraded; new writes require the full schema."""
    if not isinstance(values,dict):return values
    # QS05/QS06 prior saved profiles had an obsolete paper valuation field.
    # Do not interpret it as a new setting or rewrite the file on read.
    if scope==QUICKSWAP and set(values)=={f["key"] for f in fields(scope)}|{"qs_paper_pol_rate"}:
        values={k:v for k,v in values.items() if k!="qs_paper_pol_rate"}
    extra=SHARED_DEFAULT if scope==GENERAL else QUICK_DEFAULT if scope==QUICKSWAP else {}
    if extra and set(values)=={f["key"] for f in fields(scope)}-set(extra):
        return values | extra
    return values

NET_FIELDS = (
    field("mode","Execution mode","choice",choices=["Dry-Run","Normal"],editable=False,group="Execution"),
    field("enabled","m.USDT route enabled","boolean",group="m.USDT route"),
    field("amount","Trade amount","decimal","METIS",group="m.USDT route"),
    field("profit_threshold","Minimum profit","decimal","m.USDT",group="m.USDT route"),
    field("usdc_present","Configure m.USDC route","boolean",group="m.USDC route"),
    field("usdc_enabled","Route enabled","boolean",group="m.USDC route"),
    field("usdc_amount","Trade amount","decimal","METIS",group="m.USDC route"),
    field("usdc_profit_threshold","Minimum profit","decimal","m.USDC",group="m.USDC route"),
    *tuple(field(k,l,"integer","s",minimum=1,maximum=86400,group="Timing") for k,l in (
        ("interval","Cycle interval"),("retry_interval","Retry interval"),
        ("liquidity_interval","Liquidity refresh"),("balance_interval","Balance refresh"),
        ("quote_validity","Quote validity"),("deadline","Swap deadline"),
        ("receipt_timeout","DEX receipt timeout"))),
    field("gas_multiplier","Gas multiplier","integer",minimum=1,maximum=100,group="Execution"),
    field("max_attempts","DEX attempts","integer",minimum=1,maximum=2,group="Execution"),
    field("slippage_bps","DEX slippage","integer","bps",minimum=0,maximum=9999,group="Execution"),
    field("fee_cap","Maximum DEX fee","decimal","METIS",group="Execution"),
    field("max_loss","Maximum loss","decimal","stable token",group="Execution"),
    field("allowance_cap","Allowance cap","decimal","stable token",group="Execution"),
    field("reserve","Native reserve","decimal","METIS",group="Execution"),
    field("second_leg_retries","Automatic second-leg retries","integer",minimum=0,maximum=0,editable=False,group="Execution"),
    field("log_level","Log level","choice",choices=["INFO","DEBUG"]),
    field("kucoin_freshness","Book freshness","integer","s",minimum=1,maximum=60,group="KuCoin"),
    field("kucoin_slippage","Limit price slippage","decimal","fraction",group="KuCoin"),
    field("kucoin_receipt_timeout","Order receipt timeout","integer","s",minimum=1,maximum=300,group="KuCoin"),
    field("kucoin_timeout","Request timeout","integer","s",minimum=1,maximum=60,group="KuCoin"),
    field("kucoin_ipv4","Prefer IPv4","boolean",group="KuCoin"),
)
PAIR_FIELDS = (
    field("enabled","Quote collection enabled","boolean"),
    field("base","Base token","address",group="Market"),
    field("quote","Quote token","address",group="Market"),
    field("pool","Pool","address",group="Market"),
    field("base_symbol","Base symbol","symbol",group="Market"),
    field("quote_symbol","Quote symbol","symbol",group="Market"),
    field("amount","Quote amount","decimal","base token",group="Market"),
)

def fields(scope):
    if scope == GENERAL: return GENERAL_FIELDS
    if scope == NETSWAP: return NET_FIELDS
    if scope not in PEERS: raise ValueError("Invalid configuration scope")
    decimals = () if scope == "celo_ubeswap_v2" else (
        field("base_decimals","Base decimals","integer",minimum=0,maximum=36,group="Market"),
        field("quote_decimals","Quote decimals","integer",minimum=0,maximum=36,group="Market"),
    )
    return (*PAIR_FIELDS, *decimals, *(dict(f, inherit=True) for f in PEER_TIMING_FIELDS),
            *(QUICK_FIELDS if scope==QUICKSWAP else ()))


def validate(scope, values):
    """Allow only exact public fields, canonical safe scalar types, bounded precision."""
    specs = fields(scope)
    if not isinstance(values, dict) or set(values) != {f["key"] for f in specs}:
        raise ValueError("Invalid configuration fields")
    out = {}
    for f in specs:
        key, kind = f["key"], f["kind"]
        v = values[key]
        if v is None and f["inherit"]:
            out[key] = None
            continue
        if kind == "boolean":
            valid = type(v) is bool
        elif kind == "integer":
            valid = type(v) is int and f["min"] <= v <= f["max"]
        elif kind == "choice":
            valid = isinstance(v,str) and v in f["choices"]
        elif kind == "decimal":
            valid = isinstance(v,str) and DECIMAL.fullmatch(v) is not None
            if valid:
                # Reject exponent, oversized input and numeric JSON (including NaN).
                v = format(Decimal(v),"f")
        elif kind == "address":
            valid = isinstance(v,str) and ADDRESS.fullmatch(v) is not None and int(v,16) != 0
            if valid: v = v.lower()
        elif kind == "symbol":
            valid = isinstance(v,str) and SYMBOL.fullmatch(v) is not None
        else:
            valid = False
        if not valid: raise ValueError("Invalid configuration value")
        out[key] = v
    if scope in PEERS:
        if len({out["base"],out["quote"],out["pool"]}) != 3 or Decimal(out["amount"]) <= 0:
            raise ValueError("Invalid market")
        if scope != "celo_ubeswap_v2":
            atomic_amount(out["amount"],out["base_decimals"])
        elif Decimal(out["amount"]) >= 2**112:
            raise ValueError("Invalid amount")
    if scope == QUICKSWAP:
        for key in ("qs_fee_cap","qs_reserve"):
            value=Decimal(out[key])
            num,den=value.as_integer_ratio()
            if num*10**18%den or num*10**18//den>=2**256:
                raise ValueError("Invalid POL precision")
        if Decimal(out["qs_profit_threshold"])>=10**12:
            raise ValueError("Invalid QuickSwap policy")
    if scope == NETSWAP:
        if not Decimal(out["kucoin_slippage"]) < 1:
            raise ValueError("Invalid KuCoin slippage")
    return out


def atomic_amount(amount, decimals):
    numerator, denominator = Decimal(amount).as_integer_ratio()
    units, remainder = divmod(numerator * 10**decimals, denominator)
    if remainder or not 0 < units < 2**112:
        raise ValueError("Invalid amount precision or range")
    return units


def effective(scope, values, general):
    return {k:general[k] if v is None else v for k,v in values.items()} if scope in PEERS else values.copy()


def fixed_fields(scope):
    """Typed public constants, not owner-editable settings nor live claims."""
    if scope==GENERAL: return {}
    common={"chain_id":"integer","router":"address","factory":"address"}
    if scope==NETSWAP:
        return common | {"metis":"address","m_usdt":"address","m_usdc":"address",
            "default_pair":"address","usdc_pair":"address","gas_oracle":"address",
            "native_decimals":"integer","stable_decimals":"integer","shanghai_block":"integer"}
    if scope=="polygon_quickswap_v2":
        return common | {"init_hash":"hash","prague_block":"integer","rio_block":"integer","rio_coinbase":"address"}
    if scope in PEERS:return common | {"init_hash":"hash"}
    raise ValueError("Invalid scope")


def validate_fixed(scope,values):
    specs=fixed_fields(scope)
    if not isinstance(values,dict) or set(values)!=set(specs):
        raise ValueError("Invalid fixed configuration")
    for key,kind in specs.items():
        v=values[key]
        if kind=="integer": valid=type(v) is int and 0<=v<=2**53-1
        elif kind=="address": valid=isinstance(v,str) and ADDRESS.fullmatch(v) is not None
        else: valid=isinstance(v,str) and HEX.fullmatch(v) is not None
        if not valid: raise ValueError("Invalid fixed configuration")
    return values


def net_values(settings):
    """Normalized actual managed values; shared with applied telemetry."""
    result={}
    for f in fields(NETSWAP):
        k=f["key"]
        if k.startswith("usdc_") or k.startswith("kucoin_"): continue
        v=getattr(settings,k)
        result[k]=format(v,"f") if isinstance(v,Decimal) else v
    second=settings.usdc
    result.update(usdc_present=second is not None,
                  usdc_enabled=second.enabled if second else False,
                  usdc_amount=format(second.amount,"f") if second else "50",
                  usdc_profit_threshold=format(second.profit_threshold,"f") if second else "0.15")
    for k in ("freshness","slippage","receipt_timeout","timeout","ipv4"):
        v=getattr(settings.kucoin,k)
        result["kucoin_"+k]=format(v,"f") if isinstance(v,Decimal) else v
    return validate(NETSWAP,result)

