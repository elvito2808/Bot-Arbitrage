"""Read-only KuCoin per-symbol cycles consuming the shared market client."""

from threading import RLock


from .client import FeePolicy, number
from .config import SYMBOLS
from .transport import Unavailable


class QuoteWorker:
    def __init__(self, client, symbol, *, buy_policy=None, sell_policy=None,
                 private_balances=False, logger=None):
        self.client, self.symbol, self.logger = client, symbol, logger
        self.amount, self.interval = SYMBOLS[symbol], client.settings.interval
        self.enabled, self.private_balances = True, private_balances
        self._policies = (buy_policy, sell_policy)
        self._lock = RLock()

    def control(self, command, changes):
        if command != "RELOAD" or not isinstance(changes, dict) or set(changes) - {
            "amount", "interval", "enabled", "log_level", "mode", "profit_threshold"
        }:
            raise ValueError("invalid KuCoin RELOAD controls")
        with self._lock:
            amount, interval, enabled, level = (changes.get(k, default) for k, default in (
                ("amount", self.amount), ("interval", self.interval), ("enabled", self.enabled), ("log_level", None)
            ))
            if (changes.get("mode", "Simulation") != "Simulation" or type(interval) is not int or interval <= 0
                    or type(enabled) is not bool or level not in (None, "INFO", "DEBUG")):
                raise ValueError("invalid KuCoin Simulation controls")
            updated = number(amount)
            if "profit_threshold" in changes:
                # Belongs to the corresponding DEX Worker and is validated here
                # only when reusing the same operator JSON document.
                number(changes["profit_threshold"], zero=True)
            self.amount, self.interval, self.enabled = updated, interval, enabled
            if level and self.logger:
                self.logger.setLevel(level)
            return "APPLIED"

    def tick(self):
        with self._lock:
            if not self.enabled:
                return None
            if self.private_balances:
                balances = self.client.balances()
                if self.logger:
                    for code in (self.symbol.split("-")[0], "USDT"):
                        balance = balances.get(code)
                        if balance:
                            self.logger.info("KuCoin %s available=%s held=%s", code, balance.available, balance.held)
            # If the account fee policy is unknown, provide explicitly indicative
            # quote-currency estimates. These never flow into the DEX adapter.
            indicative = any(policy is None for policy in self._policies)
            quotes = self.client.quotes(self.symbol, self.amount, *(
                policy if policy is not None else FeePolicy("quote") for policy in self._policies
            ))
            if self.logger:
                for quote in quotes:
                    self.logger.info("KuCoin %s %s source=%s size=%s effective=%s gross=%s fee=%s %s net=%s %s",
                                     self.symbol, quote.side, quote.book.source, quote.net_size,
                                     quote.effective_price, quote.gross, quote.fee, quote.fee_currency,
                                     quote.net_total, "indicative fee assumption" if indicative else "estimate")
                    self.logger.debug("KuCoin %s exchange_ms=%d received=%s expires=%s available=%s worst=%s",
                                      quote.side, quote.book.exchange_ms, quote.book.received, quote.expires,
                                      quote.available, quote.worst)
            return None if indicative else quotes

    def run(self, stop):
        while not stop.is_set():
            start = self.client.clock()
            try:
                self.tick()
            except Unavailable:
                if self.logger:
                    self.logger.warning("KuCoin full-volume market or account observation unavailable")
            used = self.client.clock() - start
            stop.wait(self.interval if used >= self.interval else self.interval - used)
