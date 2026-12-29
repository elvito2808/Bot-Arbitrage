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

    def test_cycle_console_contains_actual_prices_and_missing_direction(self):
        p=object.__new__(Projection)
        logger,trades=Mock(),Mock()
        p.loggers={"ORBS/USDC.e":(logger,trades)}
        p.cycle_records={}
        p.sink=lambda _:None
        p.cycle_started("ORBS/USDC.e",7,D(10000),"Dry-Run")
        p.quote("ORBS/USDC.e",Mock(buy_price=D("0.0058"),sell_price=D("0.0056"),block=17),None,None,None)
        p.market_price("ORBS/USDC.e","sell",D("0.0059"))
        with patch("shared_projection.finance.paper"),patch.object(p,"_notice",create=True):
            p.paper("ORBS/USDC.e","buy",Mock(target=D(10000)),Mock(),Mock(estimated_profit=D("0.4"),bounded_profit=D("0.3"),funding="sufficient"),D("0.2"),lambda:1)
        p.decision("ORBS/USDC.e","buy","filled_dry_run")
        p.cycle("ORBS/USDC.e","filled_dry_run",7,20,"execution")
        text=logger.info.call_args.args[0]
        self.assertIn("Cycle 7",text)
        self.assertIn("DEX buy=0.0058 sell=0.0056",text)
        self.assertIn("KuCoin buy=unavailable sell=0.0059",text)
        self.assertIn("net estimate=0.4 USDT",text)
        self.assertIn("Sell DEX / Buy KuCoin: not evaluated",text)
        self.assertIn("filled_dry_run",text)
        self.assertNotIn("ORBS/USDC.e",p.cycle_records)


    def test_quickswap_final_dex_totals_available_even_without_kucoin(self):
        p=object.__new__(Projection)
        logger,trades=Mock(),Mock()
        p.loggers={"ORBS/USDC.e":(logger,trades)}
        p.cycle_records={}
        p.market_issues={("ORBS-USDT",None):"stale_or_future_snapshot"}
        p.sink=lambda _:None
        p.cycle_started("ORBS/USDC.e",7,D(10000),"Dry-Run")
        p.quote("ORBS/USDC.e",Mock(buy_price=D("0.0054755340"),sell_price=D("0.0054387122"),block=17,
                amount=10000*10**18,buy=54755340,sell=54387122),None,None,None)
        p.cycle("ORBS/USDC.e","SKIP",7,20,"kucoin_price")
        line=logger.info.call_args.args[0]
        self.assertIn("DEX final buy=0.0054759811 sell=0.0054382651",line)
        self.assertIn("total buy=54.759811 sell=54.382651 USDT",line)
        self.assertIn("KuCoin buy=unavailable sell=unavailable",line)
        self.assertIn("KuCoin status=stale_or_future_snapshot",line)
        self.assertIn("Buy DEX / Sell KuCoin: not evaluated",line)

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
