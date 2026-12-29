from contextlib import redirect_stdout
from decimal import Decimal as D
from io import StringIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch
from control_protocol import NETSWAP, QUICKSWAP
import operator_menu as menu
from operator_console import command, follow
from shared_projection import Projection


class OperatorConsoleTests(TestCase):
    def test_menu_exact_hierarchy_and_each_worker_console(self):
        for i,worker in enumerate((NETSWAP,QUICKSWAP,"cronos_mmfinance_v2","celo_ubeswap_v2"),1):
            with patch("os.geteuid",return_value=0), patch("builtins.input",side_effect=["5",str(i),"7","0","0","9"]) as prompts, patch("operator_menu.console") as console:
                menu.menu()
                console.assert_called_once_with(worker,"console")
                self.assertIn("9. Exit",prompts.call_args_list[0].args[0])
                self.assertIn("7. Console",prompts.call_args_list[2].args[0])

    def test_shared_local_action_does_not_control_other_worker(self):
        for worker in (NETSWAP,QUICKSWAP):
            with patch("operator_menu.selected",return_value=True),patch.object(menu.owner,"action") as global_action, patch("operator_menu.peer_action") as peer, patch("independent_worker_operator.command") as independent:
                for action in ("start","stop","restart"):
                    menu.worker_action(worker,action)
                    independent.assert_called_with(worker,action)
                self.assertEqual(independent.call_count,3)
                global_action.assert_not_called();peer.assert_not_called()

    def test_streams_only_new_records_and_interrupt_is_safe(self):
        args=command(NETSWAP,"console",shared=True,usdc=True,state=Path("/fixture"))
        self.assertEqual(args[-6:-2],["-q","-n","0","-F"])
        self.assertEqual(args[-2:],["/fixture/logs/METIS/arbitrage_bot.log","/fixture/logs/METIS_USDC/arbitrage_bot.log"])
        q=command(QUICKSWAP,"console",shared=True)
        self.assertTrue(q[-1].endswith("QUICKSWAP/arbitrage_bot.log"))
        peer=command("celo_ubeswap_v2","console",shared=True)
        self.assertIn("-f",peer);self.assertIn("0",peer)
        runner=Mock(side_effect=KeyboardInterrupt)
        with redirect_stdout(StringIO()) as out:follow(QUICKSWAP,"console",shared=True,run=runner)
        runner.assert_called_once()
        self.assertIn("Returned",out.getvalue())

    def quick_projection(self):
        p=object.__new__(Projection)
        logger,trades=Mock(),Mock()
        p.loggers={"ORBS/USDC.e":(logger,trades)}
        p.cycle_records={}
        p.sink=lambda _:None
        return p,logger,trades

    def quick_quote(self,p,number=7,mode="Dry-Run"):
        p.cycle_started("ORBS/USDC.e",number,D(10000),mode)
        p.quote("ORBS/USDC.e",Mock(buy_price=D("0.0054755340"),sell_price=D("0.0054387122"),block=17,
                amount=10000*10**18,buy=54755340,sell=54387122),None,None,None)

    def test_quickswap_exact_owner_multiline_report_from_observed_cycle(self):
        p,logger,trades=self.quick_projection()
        self.quick_quote(p)
        p.market_price("ORBS/USDC.e","buy",D("0.0054676824"))
        p.market_price("ORBS/USDC.e","sell",D("0.005432"))
        with patch("shared_projection.finance.paper"),patch.object(p,"_notice",create=True):
            for side,buy_gross,buy_cost,sell_gross,sell_cost,estimate,bound,funding in (
                    ("buy","54.755340","0.004471","54.320000","0.054320","-0.494131","-0.499616","sufficient"),
                    ("sell","54.676824","0.054680","54.387122","0.004471","-0.348853","-0.467577","insufficient")):
                buy=Mock(target=D(10000),gross=D(buy_gross),observed_cost=D(buy_cost))
                sell=Mock(gross=D(sell_gross),observed_cost=D(sell_cost))
                p.paper("ORBS/USDC.e",side,buy,sell,Mock(estimated_profit=D(estimate),
                    bounded_profit=D(bound),funding=funding),D("0.2"),lambda:1)
        p.cycle("ORBS/USDC.e","OBSERVED",7,20,"pricing")
        self.assertEqual([x.args[0] for x in logger.info.call_args_list],[
            "Starting arbitrage check cycle",
            "Quickswap Orbs_USDC.e prices: Sell=0.0054382651, Buy=0.0054759811",
            "KuCoin Orbs/USDT prices: Sell=0.0054320000, Buy=0.0054676824",
            "Sell Quickswap , Buy KuCoin for Orbs_USDC.e: Total Cost USDT=54.731504, USDC.e=54.382651, Profit=-0.348853",
            "Buy Quickswap, Sell KuCoin for Orbs_USDC.e: Total Cost USDC.e=54.759811, USDT=54.265680, Profit=-0.494131",
            "No Arbitrage",
        ])
        self.assertNotIn("ORBS/USDC.e",p.cycle_records)
        trades.info.assert_not_called()

    def test_cycle_console_contains_actual_prices_and_missing_direction(self):
        p,logger,trades=self.quick_projection()
        self.quick_quote(p)
        p.market_price("ORBS/USDC.e","sell",D("0.0059"))
        with patch("shared_projection.finance.paper"),patch.object(p,"_notice",create=True):
            p.paper("ORBS/USDC.e","buy",Mock(target=D(10000),gross=D("54.755340"),observed_cost=D("0.004471")),
                Mock(gross=D("55.215026"),observed_cost=D("0.055215")),
                Mock(estimated_profit=D("0.4"),bounded_profit=D("0.3"),funding="sufficient"),D("0.2"),lambda:1)
        p.decision("ORBS/USDC.e","buy","filled_dry_run")
        p.cycle("ORBS/USDC.e","filled_dry_run",7,20,"execution")
        lines=[x.args[0] for x in logger.info.call_args_list]
        self.assertEqual(lines[:5],[
            "Starting arbitrage check cycle",
            "Quickswap Orbs_USDC.e prices: Sell=0.0054382651, Buy=0.0054759811",
            "KuCoin Orbs/USDT prices: Sell=0.0059000000, Buy=unavailable",
            "Sell Quickswap , Buy KuCoin for Orbs_USDC.e: Total Cost USDT=unavailable, USDC.e=54.382651, Profit=unavailable",
            "Buy Quickswap, Sell KuCoin for Orbs_USDC.e: Total Cost USDC.e=54.759811, USDT=55.159811, Profit=0.400000",
        ])
        self.assertIn("Eligible opportunity: Orbs_USDC.e, Buy Quickswap",lines)
        self.assertIn("Arbitrage outcome: filled_dry_run (stage=execution)",lines)
        self.assertNotIn("No Arbitrage",lines)
        trades.info.assert_called_once_with("Hypothetical fill recorded in paper journal")
        self.assertNotIn("ORBS/USDC.e",p.cycle_records)

    def test_quickswap_final_dex_totals_available_even_without_kucoin(self):
        p,logger,_=self.quick_projection()
        p.market_issues={("ORBS-USDT",None):"stale_or_future_snapshot"}
        self.quick_quote(p)
        p.cycle("ORBS/USDC.e","SKIP",7,20,"kucoin_price")
        self.assertEqual([x.args[0] for x in logger.info.call_args_list],[
            "Starting arbitrage check cycle",
            "Quickswap Orbs_USDC.e prices: Sell=0.0054382651, Buy=0.0054759811",
            "KuCoin Orbs/USDT prices: Sell=unavailable, Buy=unavailable",
            "Sell Quickswap , Buy KuCoin for Orbs_USDC.e: Total Cost USDT=unavailable, USDC.e=54.382651, Profit=unavailable",
            "Buy Quickswap, Sell KuCoin for Orbs_USDC.e: Total Cost USDC.e=54.759811, USDT=unavailable, Profit=unavailable",
            "KuCoin status=stale_or_future_snapshot",
            "Arbitrage check incomplete (Outcome=SKIP, stage=kucoin_price)",
        ])
        logger.reset_mock()
        p.cycle_started("ORBS/USDC.e",8,D(10000),"Dry-Run")
        p.failure("ORBS/USDC.e",8,"dex_quote","transport_failed")
        p.cycle("ORBS/USDC.e","ERROR",8,251,"dex_quote")
        logger.error.assert_called_once_with("Cycle %s %s: %s (%s)",8,"ORBS/USDC.e","dex_quote","transport_failed")
        self.assertEqual([x.args[0] for x in logger.info.call_args_list],[
            "Starting arbitrage check cycle",
            "Quickswap Orbs_USDC.e prices: Sell=unavailable, Buy=unavailable",
            "KuCoin Orbs/USDT prices: Sell=unavailable, Buy=unavailable",
            "Sell Quickswap , Buy KuCoin for Orbs_USDC.e: Total Cost USDT=unavailable, USDC.e=unavailable, Profit=unavailable",
            "Buy Quickswap, Sell KuCoin for Orbs_USDC.e: Total Cost USDC.e=unavailable, USDT=unavailable, Profit=unavailable",
            "Arbitrage check incomplete (Outcome=ERROR, stage=dex_quote)",
        ])

    def test_quickswap_normal_uses_existing_cash_bounds_and_does_not_claim_fill(self):
        p,logger,trades=self.quick_projection()
        self.quick_quote(p,mode="Normal")
        p.market_price("ORBS/USDC.e","buy",D("0.0054676824"))
        p.market_price("ORBS/USDC.e","sell",D("0.005432"))
        policy=Mock(threshold=D("0.2"),amount=D(10000))
        with patch("shared_projection.finance.normal"),patch.object(p,"_notice",create=True):
            p.normal("ORBS/USDC.e","buy",policy,Mock(cash_floor=D("-54.9")),Mock(cash_floor=D("54.2")),D("-0.7"),lambda:1)
            p.normal("ORBS/USDC.e","sell",policy,Mock(cash_floor=D("54.2")),Mock(cash_floor=D("-54.8")),D("-0.6"),lambda:1)
        p.cycle("ORBS/USDC.e","OBSERVED",7,20,"pricing")
        lines=[x.args[0] for x in logger.info.call_args_list]
        self.assertEqual(lines[3:6],[
            "Sell Quickswap , Buy KuCoin for Orbs_USDC.e: Total Cost USDT=54.800000, USDC.e=54.200000, Profit=-0.600000",
            "Buy Quickswap, Sell KuCoin for Orbs_USDC.e: Total Cost USDC.e=54.900000, USDT=54.200000, Profit=-0.700000",
            "No Arbitrage",
        ])
        trades.info.assert_not_called()

    def test_shared_metis_preserves_exact_owner_cycle_order_and_totals(self):
        from logging_utils import SharedMetisCycleLog
        p=object.__new__(Projection)
        logger,trades=Mock(),Mock()
        p.loggers={"METIS":(logger,trades),"METIS/m.USDC":(Mock(),Mock())}
        p.cycle_records={}
        p.sink=lambda _:None
        p.metis_report=SharedMetisCycleLog({"m.USDC":D(50),"m.USDT":D(50)},5)
        for name,price,buy_total,sell_total in (("METIS","0.80280864","40.140432","39.860129"),
                                                ("METIS/m.USDC","0.60210648","30.105324","29.895097")):
            p.cycle_started(name,7,D(50),"Dry-Run","revision")
            p.quote(name,Mock(buy_price=D(price),sell_price=D("0.79720258" if name=="METIS" else "0.59790194"),block=17),None,None,None)
            p.market_price(name,"buy",D("1"));p.market_price(name,"sell",D("0.99"))
            with patch("shared_projection.finance.paper"),patch.object(p,"_notice",create=True):
                for side,cost,proceeds in (("buy",D(buy_total),D("49.450000")),("sell",D("50.050000"),D(sell_total))):
                    b=Mock(target=D(50),gross=cost,observed_cost=D(0))
                    s=Mock(gross=proceeds,observed_cost=D(0))
                    p.paper(name,side,b,s,Mock(estimated_profit=proceeds-cost,bounded_profit=None,funding="sufficient"),D(25),lambda:1)
            p.cycle(name,"OBSERVED",7,20,"pricing")
            if name=="METIS":logger.info.assert_not_called()
        self.assertEqual([x.args[0] for x in logger.info.call_args_list],[
            "Starting arbitrage check cycle",
            "Netswap Metis_m.USDC prices: Sell=0.59790194, Buy=0.60210648",
            "Netswap Metis_m.USDT prices: Sell=0.79720258, Buy=0.80280864",
            "KuCoin Metis/USDT prices: Sell=0.99000000, Buy=1.00000000",
            "Sell Netswap, Buy KuCoin for Metis_m.USDC: Total Cost USDT=50.050000, m.USDC=29.895097, Profit=-20.154903",
            "Buy Netswap, Sell KuCoin for Metis_m.USDC: Total Cost m.USDC=30.105324, USDT=49.450000, Profit=19.344676",
            "Sell Netswap, Buy KuCoin for Metis_m.USDT: Total Cost USDT=50.050000, m.USDT=39.860129, Profit=-10.189871",
            "Buy Netswap, Sell KuCoin for Metis_m.USDT: Total Cost m.USDT=40.140432, USDT=49.450000, Profit=9.309568",
            "No Arbitrage",
        ])

    def test_different_generations_never_merge_and_timeout_reports_missing_route(self):
        from logging_utils import SharedMetisCycleLog
        now=[0]
        report=SharedMetisCycleLog({"m.USDT":D(50),"m.USDC":D(50)},5,clock=lambda:now[0])
        logger=Mock()
        row=dict(number=7,mode="Dry-Run",started=0,generation="old",dex={},cex={},directions={},outcome="SKIP")
        report.add(logger,"m.USDT",row)
        report.add(logger,"m.USDC",row|{"generation":"new"})
        self.assertEqual(sum(c.args[0]=="Starting arbitrage check cycle" for c in logger.info.call_args_list),1)
        now[0]=5
        report.flush(logger)
        self.assertEqual(sum(c.args[0]=="Starting arbitrage check cycle" for c in logger.info.call_args_list),2)
        self.assertEqual(sum(c.args[0]=="Arbitrage check incomplete" for c in logger.info.call_args_list),2)
        self.assertNotIn("No Arbitrage",[c.args[0] for c in logger.info.call_args_list])
