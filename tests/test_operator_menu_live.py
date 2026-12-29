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
        self.assertEqual(args[-5:-2],["-n","0","-F"])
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
