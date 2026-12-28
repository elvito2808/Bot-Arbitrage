"""Owner-approved QS06 calculation assumptions, not live market certificates."""
from decimal import Decimal

POLICY_REVISION = "QS06-owner-2026-12-29"
QUICKSWAP_NETWORK_USDT = Decimal("0.004471")
KUCOIN_SPOT_FEE = Decimal("0.001")


def record():
    # Bound to explicit approval in both modes. Actual token/gas/fill evidence
    # and protected account identity remain required at execution time.
    return {"revision":POLICY_REVISION,"quickswap_network_usdt":str(QUICKSWAP_NETWORK_USDT),
            "quickswap_pool_fee":"0.003","kucoin_fee":str(KUCOIN_SPOT_FEE),
            "kucoin_fee_currency":"USDT","stable_value":"1","orbs_volume":"10000"}
