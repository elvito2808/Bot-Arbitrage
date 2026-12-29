"""Per-Worker adaptation of the Zilliqa bot's three-file logging."""

from decimal import Decimal
import logging
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler
from pathlib import Path
import re


def worker_logging(worker, directory="logs", level="INFO", *, chain_id="N/A"):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", worker) or level not in {"INFO", "DEBUG"}:
        raise ValueError("invalid Worker logging configuration")
    folder = Path(directory).resolve() / worker
    folder.mkdir(parents=True, exist_ok=True)
    logger = logging.Logger(f"arbitrage.{worker}", level)
    trades = logging.Logger(f"arbitrage.{worker}.trades", logging.INFO)
    context = {"block": "N/A", "chain_id": "N/A"}
    plain = "%(levelname)s: [%(worker)s] %(message)s (Block: %(block)s, ChainID: %(chain_id)s)"
    dated = "[%(asctime)s] " + plain
    general = TimedRotatingFileHandler(
        folder / "arbitrage_bot.log", when="midnight", backupCount=7, utc=True, encoding="utf-8"
    )
    errors = RotatingFileHandler(folder / "errors.log", maxBytes=50 * 1024**2,
                                 backupCount=0, encoding="utf-8")
    errors.setLevel(logging.ERROR)
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    for handler, format_string in ((general, dated), (errors, dated), (console, dated)):
        handler.setFormatter(logging.Formatter(format_string, defaults=context))
        logger.addHandler(handler)
    trade = RotatingFileHandler(folder / "trades.log", maxBytes=50 * 1024**2,
                                backupCount=0, encoding="utf-8")
    trade.setFormatter(logging.Formatter("[%(asctime)s] [%(worker)s] %(message)s"))
    trades.addHandler(trade)
    return (logging.LoggerAdapter(logger, {"worker": worker, "chain_id": chain_id}),
            logging.LoggerAdapter(trades, {"worker": worker}))


class CycleCapture:
    """Forward approved messages unchanged to the original console/file logger.
    Capture only the formatter's allowlisted INFO/WARNING messages for the
    dashboard; reject arbitrary logger text rather than reading raw log files.
    """
    def __init__(self,logger,emit):
        self.logger,self.emit,self.lines=logger,emit,[]

    def _write(self,level,message,*args):
        getattr(self.logger,level)(message,*args)
        if level!="debug":
            try:self.lines.append(message%args if args else message)
            except Exception:pass

    def info(self,message,*args):self._write("info",message,*args)
    def warning(self,message,*args):self._write("warning",message,*args)
    def debug(self,message,*args):self._write("debug",message,*args)

    def finish(self):
        try:
            from telemetry_schema import cycle_lines
            self.emit(cycle_lines(self.lines))
        except Exception:pass


def publish_metis_cycle(lines):
    from telemetry_writer import log
    log("cycle_report",lines=lines)


class MetisCycleLog:
    """Display only observations the current cycle already made."""
    routes = ("m.USDC", "m.USDT")

    def __init__(self, logger, sizes):
        self.logger = CycleCapture(logger,publish_metis_cycle)
        self.sizes = sizes
        self.dex = {}
        self.market = {}
        self.totals = {}
        self.eligible = set()
        self.opportunities = set()
        self.incomplete = False
        self.logger.info("Starting arbitrage check cycle")

    def normal(self, worker, side, first, second, eligible):
        stable = "m.USDC" if worker == "METIS/m.USDC" else "m.USDT"
        other = "buy" if side == "sell" else "sell"
        if first.display_price is not None:
            self.dex.setdefault(stable, {})[side] = first.display_price
        if second.display_price is not None:
            self.market.setdefault(stable, {})[other] = second.display_price
        buy, sell = (first, second) if side == "buy" else (second, first)
        self.totals[stable, side] = (-buy.cash_floor, sell.cash_floor, first.cash_floor + second.cash_floor)
        if eligible:
            self.eligible.add((stable, side))

    def opportunity(self, stable, side, profit, threshold):
        self.opportunities.add((stable, side))
        self.logger.debug("Arbitrage opportunity detected: Metis_%s, %s Netswap, Profit=%s, Threshold=%s",
                         stable, side.capitalize(), profit, threshold)

    def skipped(self, stable, side, reason):
        self.logger.warning("Arbitrage skipped: Metis_%s, %s Netswap: %s", stable, side.capitalize(), reason)

    @staticmethod
    def prices(values):
        def price(side):
            return f"{values[side]:.8f}" if side in values else "unavailable"
        return f"Sell={price('sell')}, Buy={price('buy')}"

    def finish(self):
        info = self.logger.info
        active = [s for s in self.routes if s in self.sizes]
        complete = bool(active) and not self.incomplete
        for stable in self.routes:
            label = f"Netswap Metis_{stable} prices: "
            if stable not in active:
                info(label + "disabled")
                continue
            values = self.dex.get(stable, {})
            info(label + self.prices(values))
            complete &= len(values) == 2

        books = [self.market.get(s, {}) for s in active]
        if active and all(self.sizes[s] == self.sizes[active[0]] and self.market.get(s, {}) == books[0]
                          for s in active):
            info("KuCoin Metis/USDT prices: " + self.prices(books[0]))
        else:
            for stable, values in zip(active, books):
                info(f"KuCoin Metis/USDT prices (Metis_{stable}, size={self.sizes[stable]:f}): "
                     + self.prices(values))
        complete &= all(len(book) == 2 for book in books)
        for stable in active:
            for side, direction, paid, received in (
                    ("sell", "Sell Netswap, Buy KuCoin", "USDT", stable),
                    ("buy", "Buy Netswap, Sell KuCoin", stable, "USDT")):
                label = f"{direction} for Metis_{stable}: "
                row = self.totals.get((stable, side))
                if row is None:
                    info(label + "unavailable")
                    complete = False
                    continue
                cost, proceeds, profit = row
                info(label + f"Total Cost {paid}={cost:.6f}, {received}={proceeds:.6f}, Profit={profit:.6f}")
        if self.eligible:
            for stable, side in sorted(self.eligible):
                info(f"Eligible opportunity: Metis_{stable}, {side.capitalize()} Netswap")
        if not complete:
            info("Arbitrage check incomplete")
        elif not self.eligible and not self.opportunities:
            info("No Arbitrage")
        self.logger.finish()


class SharedMetisCycleLog:
    """Restore the owner-approved METIS-LOG-FORMAT-001 report.

    The two routes have independent execution loops. Pair only matching
    contemporaneous cycle observations, never a previous price or result.
    An unmatched report is flushed at the next cycle/timeout as incomplete.
    This is display-only: no worker waits for the other or queries a provider.
    """

    def __init__(self, sizes, interval, *, clock=None):
        from threading import Lock
        from time import monotonic
        self.sizes = dict(sizes)
        self.interval = interval
        self.clock = clock or monotonic
        self.lock = Lock()
        self.pending = {}

    def add(self, logger, stable, record):
        if stable not in self.sizes:
            return  # statically disabled route; identified in the other report
        with self.lock:
            self._flush_due(logger)
            now = self.clock()
            # A second cycle on the same route, or a differently numbered /
            # noncontemporaneous cycle, cannot complete the pending report.
            if self.pending and (stable in self.pending or any(
                    old["number"] != record["number"] or old["mode"] != record["mode"]
                    or old.get("generation") != record.get("generation") or abs(old["started"] - record["started"]) >= self.interval
                    for _, old in self.pending.values())):
                self._emit(logger)
            self.pending[stable] = (now, record)
            if set(self.pending) == set(self.sizes):
                self._emit(logger)

    def flush(self, logger, *, force=False):
        with self.lock:
            if force and self.pending:
                self._emit(logger)
            else:
                self._flush_due(logger)

    def _flush_due(self, logger):
        if self.pending and self.clock() - min(t for t, _ in self.pending.values()) >= self.interval:
            self._emit(logger)

    def _emit(self, logger):
        pending, self.pending = self.pending, {}
        report = MetisCycleLog(logger, self.sizes)
        for stable, (_, row) in pending.items():
            report.dex[stable] = row["dex"]
            report.market[stable] = row["cex"]
            if row["outcome"] in ("ERROR", "SKIP", "DISABLED", "UNKNOWN", "INCOMPLETE"):
                report.incomplete = True
            for side, direction in row["directions"].items():
                totals = direction.get("totals")
                if totals is not None:
                    report.totals[stable, side] = totals
                if direction["funding"] == "unknown":
                    report.incomplete = True
                threshold = direction["threshold"]
                comparison = direction["bounded"] if direction["bounded"] is not None else direction["estimate"]
                if comparison is not None and comparison > threshold:
                    report.opportunities.add((stable, side))
                    if direction["funding"] in ("sufficient", "checked on admission") and direction["decision"] not in (
                            "INSUFFICIENT", "STALE", "DISARMED", "BLOCKED", "PAUSED"):
                        report.eligible.add((stable, side))
                    elif direction["funding"] == "insufficient" or direction["decision"] == "INSUFFICIENT":
                        report.skipped(stable, side, "Insufficient balance")
                    else:
                        report.skipped(stable, side, "Opportunity not admitted")
        if set(pending) != set(self.sizes):
            report.incomplete = True
        report.finish()

def quickswap_cycle_log(logger, record, outcome, stage, *, market_issue=None):
    """Owner-approved single-pair report, using only this cycle's observations."""
    def value(number, places):
        return f"{number:.{places}f}" if isinstance(number, Decimal) and number.is_finite() else "unavailable"

    def prices(book):
        return f"Sell={value(book.get('sell'), 10)}, Buy={value(book.get('buy'), 10)}"

    final = record.get("dex_final", {})
    market = record["cex"]
    logger.info("Starting arbitrage check cycle")
    # Use the final DEX unit prices including the approved fixed network cost.
    # The CEX line retains the observed full-volume price, as in NetSwap;
    # the directional totals below include the exchange fee.
    logger.info("Quickswap Orbs_USDC.e prices: " + prices(final))
    logger.info("KuCoin Orbs/USDT prices: " + prices(market))
    complete = all(value(book.get(side), 10) != "unavailable"
                   for book in (final, market) for side in ("buy", "sell"))
    opportunities = []
    for side, direction, paid, received in (
            ("sell", "Sell Quickswap , Buy KuCoin", "USDT", "USDC.e"),
            ("buy", "Buy Quickswap, Sell KuCoin", "USDC.e", "USDT")):
        row = record["directions"].get(side, {})
        totals = row.get("totals")
        if totals is None:
            # DEX-only amounts are still known when the cache is missing.
            # Do not infer the other leg or profit from a partial evaluation.
            totals = ((None, final.get("sell_total"), None) if side == "sell" else
                      (final.get("buy_total"), None, None))
            complete = False
        cost, proceeds, profit = totals
        logger.info(f"{direction} for Orbs_USDC.e: Total Cost {paid}={value(cost, 6)}, "
                    f"{received}={value(proceeds, 6)}, Profit={value(profit, 6)}")
        comparison = row.get("bounded")
        if comparison is None:
            comparison = row.get("estimate")
        threshold = row.get("threshold")
        if comparison is None or threshold is None or row.get("funding") == "unknown":
            complete = False
        if comparison is not None and threshold is not None and comparison > threshold:
            opportunities.append((side, row))

    if market_issue is not None:
        logger.info("KuCoin status=" + market_issue)
    for side, row in opportunities:
        direction = side.capitalize() + " Quickswap"
        decision = row["decision"]
        if row["funding"] == "insufficient" or decision == "INSUFFICIENT":
            logger.warning(f"Arbitrage skipped: Orbs_USDC.e, {direction}: Insufficient balance")
        elif row["funding"] in ("sufficient", "checked on admission") and decision not in (
                "BUSY", "STALE", "DISARMED", "BLOCKED", "PAUSED", "UNKNOWN", "BELOW_THRESHOLD"):
            logger.info(f"Eligible opportunity: Orbs_USDC.e, {direction}")
        else:
            logger.warning(f"Arbitrage skipped: Orbs_USDC.e, {direction}: Opportunity not admitted")
    if outcome in ("ERROR", "SKIP", "UNKNOWN", "INCOMPLETE") or (outcome == "OBSERVED" and not complete):
        logger.info(f"Arbitrage check incomplete (Outcome={outcome}, stage={stage})")
    elif outcome != "OBSERVED":
        # A known execution/disabled/recovery outcome can legitimately leave
        # the opposite direction unevaluated. Do not label a fill as an error.
        logger.info(f"Arbitrage outcome: {outcome} (stage={stage})")
    elif not opportunities:
        logger.info("No Arbitrage")
