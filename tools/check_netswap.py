"""Owner-only read-only NetSwap diagnostic after all development stages."""

from dotenv import load_dotenv

from dex.saucerswap.rpc import RpcError
from main_bot import _metis_worker
from logging_utils import worker_logging


def main():
    load_dotenv()
    log, _ = worker_logging("METIS", level="DEBUG", chain_id=1088)
    try:
        worker = _metis_worker(log)
        worker.tick()
        estimates_complete = True
        for side in ("BUY", "SELL"):
            try:
                quote = worker.dex.quote()
                intent = worker.dex.prepare(side, quote, worker.wallet)
                gas, price = worker.dex.diagnostic_gas(intent, quote, worker.wallet)
                log.info("%s L2 gas=%d gas_price_wei=%d L2_estimate_wei=%d", side, gas, price, gas * price)
            except RpcError as error:
                log.error("%s L2 gas estimate unavailable: %s", side, error)
                estimates_complete = False
    except RpcError as error:
        log.error("METIS diagnostic incomplete: %s", error)
        return 1
    except (OSError, ValueError, KeyError, TypeError):
        log.error("METIS diagnostic incomplete; verify deployment evidence and read-only settings")
        return 1
    log.info("Read-only verification complete; native L1 fee bounds require separate evidence")
    return 0 if estimates_complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
