"""Offline cooperative worker generation and admission tests, no services or providers."""
from decimal import Decimal
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic,sleep
from unittest import TestCase
from unittest.mock import Mock,patch

from control_protocol import NETSWAP,QUICKSWAP
from independent_worker_control import FILE,Runtime,changed,initial,load,observed
from shared_workers import PaperWorker,NormalWorker


class IndependentControlTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory=Path(temp.name)/"config"
        self.state=Path(temp.name)/"state"
        self.directory.mkdir(mode=0o700)
        self.state.mkdir(mode=0o700)
        self.uid=os.geteuid()
        with patch.dict(os.environ,{"INVOCATION_ID":"a"*32}):
            self.runtime=Runtime(self.directory,self.state,("METIS","ORBS/USDC.e"),owner=self.uid,normal_capable=True)
        self.set(initial())

    def set(self,plan):
        # Atomic replacement as the actual operator does.
        from telemetry_writer import atomic
        atomic(self.directory/FILE,plan)

    def plan(self):return load(self.directory,owner=self.uid)

    def change(self,worker,action,mode=None):
        data=changed(self.plan(),worker,action,mode)
        self.set(data)
        return data

    def observe(self,worker,invocation="a"*32):
        return observed(self.directory,self.state,worker,invocation,owner=self.uid,state_owner=self.uid)

    def until(self,condition):
        end=monotonic()+3
        while monotonic()<end:
            try:
                if condition():return
            except (OSError,ValueError,TypeError,KeyError):pass
            sleep(.02)
        self.fail("Worker acknowledgement timed out")

    def test_worker_revision_and_mode_only_change_selected_worker(self):
        old=self.plan()
        new=self.change(QUICKSWAP,"mode","Normal")
        self.assertEqual(new[NETSWAP],old[NETSWAP])
        self.assertEqual(new[QUICKSWAP]["mode"],"Normal")
        new=self.change(QUICKSWAP,"start")
        self.assertTrue(self.runtime.enabled("ORBS/USDC.e","Normal"))
        self.assertFalse(self.runtime.enabled("METIS"))
        with self.assertRaises(ValueError):changed(new,QUICKSWAP,"mode","Dry-Run")
        self.runtime.normal_capable=False
        self.assertFalse(self.runtime.enabled("ORBS/USDC.e","Normal"))
        self.runtime.normal_capable=True
        self.change(QUICKSWAP,"stop")
        self.change(QUICKSWAP,"mode","Dry-Run")
        self.runtime.recovery_pending=lambda route:route=="ORBS/USDC.e"
        actual=self.runtime.desired("ORBS/USDC.e")
        self.assertEqual(actual["mode"],"Normal")
        self.assertFalse(actual["run"])

    def test_ack_only_exact_generation_and_current_host(self):
        row=self.change(NETSWAP,"start")[NETSWAP]
        self.runtime.acknowledge("METIS",row,"active")
        self.assertEqual(self.observe(NETSWAP),"active")
        with self.assertRaises(ValueError):self.observe(NETSWAP,"b"*32)
        new=self.change(NETSWAP,"restart")[NETSWAP]
        with self.assertRaises(ValueError):self.observe(NETSWAP)
        self.runtime.acknowledge("METIS",new,"active")
        self.assertEqual(self.observe(NETSWAP),"active")

    def test_paper_cycles_stop_restart_independently_and_reuse_controller(self):
        self.change(NETSWAP,"start")
        self.change(QUICKSWAP,"start")
        stop=Event()
        self.addCleanup(stop.set)
        workers={}
        for name in ("METIS","ORBS/USDC.e"):
            w=PaperWorker(name,Mock(),Mock(),Mock(amount=Decimal(1)),Mock(),Mock(),Decimal(0),interval=.03)
            w.tick=Mock(return_value="OBSERVED")
            w.control=self.runtime
            workers[name]=w
            t=Thread(target=w.run,args=(stop,),daemon=True)
            t.start()
            self.addCleanup(lambda t=t:(stop.set(),t.join(2)))
        q,m=workers["ORBS/USDC.e"],workers["METIS"]
        self.until(lambda:q.tick.call_count>=2 and m.tick.call_count>=2)
        original=self.plan()[NETSWAP]
        self.change(QUICKSWAP,"stop")
        self.until(lambda:self.observe(QUICKSWAP)=="inactive")
        q_count,m_count=q.tick.call_count,m.tick.call_count
        self.until(lambda:m.tick.call_count>=m_count+3)
        self.assertEqual(q.tick.call_count,q_count)
        self.change(QUICKSWAP,"restart")
        self.until(lambda:self.observe(QUICKSWAP)=="active" and q.tick.call_count>q_count)
        self.assertEqual(self.plan()[NETSWAP],original)
        self.assertEqual(self.observe(NETSWAP),"active")

    def test_normal_stop_drains_existing_trade_before_acknowledgement(self):
        self.change(QUICKSWAP,"mode","Normal")
        self.change(QUICKSWAP,"start")
        pending=Event();pending.set()
        coordinator=Mock(clock=monotonic)
        coordinator.pending.side_effect=lambda route:pending.is_set()
        route=Mock(name="route")
        route.name="ORBS/USDC.e";route.interval=.03;route.retry=.03;route.policy.amount=Decimal(10000)
        worker=NormalWorker(route,coordinator)
        worker.control=self.runtime
        worker.tick=Mock(return_value="PENDING")
        stop=Event()
        t=Thread(target=worker.run,args=(stop,),daemon=True)
        t.start()
        self.addCleanup(lambda:(stop.set(),t.join(2)))
        self.until(lambda:worker.tick.call_count>=2)
        self.change(QUICKSWAP,"stop")
        self.until(lambda:self.runtime.rows["ORBS/USDC.e"]["state"]=="draining")
        with self.assertRaises(ValueError):self.observe(QUICKSWAP)
        pending.clear()
        self.until(lambda:self.observe(QUICKSWAP)=="inactive")
        count=worker.tick.call_count
        sleep(.1)
        self.assertEqual(worker.tick.call_count,count)

    def test_operator_restart_drains_then_starts_without_touching_sibling(self):
        from contextlib import nullcontext
        import independent_worker_operator as operator
        self.change(NETSWAP,"start")
        self.change(QUICKSWAP,"start")
        original=self.plan()[NETSWAP]
        requests=[]
        def wait(worker,revision):
            row=self.plan()[worker]
            self.assertEqual(row["revision"],revision)
            requests.append(row["run"])
            return True
        with patch.object(operator,"directory",return_value=self.directory),patch.object(operator,"load",side_effect=lambda *a,**k:self.plan()),patch.object(operator,"config_mode",return_value="Dry-Run"),patch.object(operator,"persist",side_effect=self.set),patch.object(operator,"wait",side_effect=wait),patch.object(operator.owner.cli,"operator_lock",side_effect=nullcontext),patch.object(operator.owner.cli,"service_state",return_value="active"),patch.object(operator.owner,"action") as host:
            self.assertTrue(operator._command(QUICKSWAP,"restart",None,web=False))
            self.assertEqual(requests,[False,True])
            self.assertEqual(self.plan()[NETSWAP],original)
            host.assert_not_called()
            self.assertTrue(self.plan()[QUICKSWAP]["run"])
            requests.clear()
            with patch.object(operator,"wait",return_value=False):
                self.assertFalse(operator._command(QUICKSWAP,"restart",None,web=False))
            self.assertFalse(self.plan()[QUICKSWAP]["run"])
            self.assertEqual(self.plan()[NETSWAP],original)
            host.assert_not_called()

    def test_web_normal_readiness_and_independent_restart(self):
        from contextlib import nullcontext
        import independent_worker_operator as operator
        self.change(NETSWAP,"start")
        self.change(QUICKSWAP,"mode","Normal")
        self.change(QUICKSWAP,"start")
        original=self.plan()[NETSWAP]
        requests=[]
        def wait(worker,revision):
            requests.append(self.plan()[worker]["run"])
            return True
        with patch.object(operator,"directory",return_value=self.directory),patch.object(operator,"load",side_effect=lambda *a,**k:self.plan()),patch.object(operator,"config_mode",return_value="Normal"),patch.object(operator,"persist",side_effect=self.set),patch.object(operator,"wait",side_effect=wait),patch.object(operator.owner.cli,"operator_lock",side_effect=nullcontext),patch.object(operator.owner.cli,"service_state",return_value="active"),patch.object(operator.owner,"action") as host,patch.object(operator,"normal_web_ready",return_value=False) as ready:
            from service_setup import SetupError
            with self.assertRaises(SetupError):operator._command(QUICKSWAP,"restart",None,web=True)
            self.assertEqual(requests,[])
            ready.return_value=True
            self.assertTrue(operator._command(QUICKSWAP,"restart",None,web=True))
            self.assertEqual(requests,[False,True])
            self.assertEqual(self.plan()[NETSWAP],original)
            host.assert_not_called()

    def test_trial_guard_and_normal_approval_checked(self):
        import independent_worker_operator as operator
        trial=self.directory/"trial.conf"
        with patch.object(operator,"TRIAL_DROPIN",str(trial)),patch.object(operator,"config_mode",return_value="Normal"),patch.object(operator,"directory",return_value=self.directory),patch.object(operator.owner,"shared_selected",return_value=True),patch("shared_control.approved",return_value=True) as approved:
            trial.touch()
            self.assertFalse(operator.normal_web_ready())
            approved.assert_not_called()
            trial.unlink()
            self.assertTrue(operator.normal_web_ready())
            approved.return_value=False
            self.assertFalse(operator.normal_web_ready())

    def test_failed_loop_recovers_only_on_new_generation(self):
        from shared_workers import supervise
        self.change(QUICKSWAP,"start")
        stop=Event()
        self.addCleanup(stop.set)
        worker=Mock()
        worker.name="ORBS/USDC.e";worker.cycle_number=1
        calls=[]
        def run(stop):
            calls.append(1)
            if len(calls)==1:raise RuntimeError("fixture")
            stop.wait(2)
        t=Thread(target=supervise,args=(worker,stop,self.runtime,run),daemon=True)
        t.start()
        self.addCleanup(lambda:(stop.set(),t.join(2)))
        self.until(lambda:self.runtime.rows["ORBS/USDC.e"]["state"]=="failed")
        sleep(.3)
        self.assertEqual(len(calls),1)
        self.change(QUICKSWAP,"restart")
        self.until(lambda:len(calls)==2)
