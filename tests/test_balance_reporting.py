import unittest
from decimal import Decimal
from unittest.mock import Mock

from logging_utils import MetisCycleLog


class BalanceReportingTests(unittest.TestCase):
    def report(self):
        log = Mock()
        report = MetisCycleLog(log, {"m.USDT": Decimal(50)})
        report.dex["m.USDT"] = report.market["m.USDT"] = {"buy": Decimal(2), "sell": Decimal(1)}
        for side in ("buy", "sell"):
            report.totals["m.USDT", side] = (Decimal(1), Decimal(2), Decimal(1))
        return log, report

    def test_profitable_but_insufficient_not_no_arbitrage(self):
        log, report = self.report()
        report.opportunity("m.USDT", "sell", Decimal("0.617123"), Decimal(".15"))
        report.skipped("m.USDT", "sell", "Insufficient balance")
        report.finish()
        self.assertNotIn(unittest.mock.call("No Arbitrage"), log.info.call_args_list)
        log.warning.assert_called_once()

    def test_no_profitable_opportunity(self):
        log, report = self.report()
        report.finish()
        log.info.assert_any_call("No Arbitrage")
