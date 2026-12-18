"""Per-Worker adaptation of the Zilliqa bot's three-file logging."""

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
    for handler, format_string in ((general, plain), (errors, dated), (console, dated)):
        handler.setFormatter(logging.Formatter(format_string, defaults=context))
        logger.addHandler(handler)
    trade = RotatingFileHandler(folder / "trades.log", maxBytes=50 * 1024**2,
                                backupCount=0, encoding="utf-8")
    trade.setFormatter(logging.Formatter("[%(asctime)s] [%(worker)s] %(message)s"))
    trades.addHandler(trade)
    return (logging.LoggerAdapter(logger, {"worker": worker, "chain_id": chain_id}),
            logging.LoggerAdapter(trades, {"worker": worker}))


class MetisCycleLog:
    """Display only observations the current cycle already made."""
    routes = ("m.USDC", "m.USDT")

    def __init__(self, logger, sizes):
        self.logger = logger
        self.sizes = sizes
        self.dex = {}
        self.market = {}
        self.totals = {}
        self.eligible = set()
        self.opportunities = set()
        self.incomplete = False
        logger.info("Starting arbitrage check cycle")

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
