"""One-request privileged broker for the four fixed units. No shell, orders or secrets.

Launched only by the reviewed systemd Unix socket template. The web process
cannot call systemctl or access trading state; the broker admits just the
dedicated dashboard UID and returns sanitized observations/outcomes.
"""
from contextlib import contextmanager, ExitStack
import hashlib
import logging
import os
from pathlib import Path
import pwd
import re
import socket
import struct
import subprocess
import time

from control_protocol import ACTIONS, NETSWAP, QUICKSWAP, STATES, UNITS, packet, receive, unknown
from lifecycle_lock import LOCK_DIR, lifecycle_lock

LOG = logging.getLogger("bot-worker-broker")
PROPERTIES = ("LoadState", "ActiveState", "MainPID", "InvocationID",
              "ActiveEnterTimestampMonotonic", "UnitFileState", "Result")


def revision(row,worker_generation=None):
    # A stale UI (or duplicate click after successful restart) cannot mutate
    # a different invocation or change a newly selected mode/boot intent.
    values = [row[key] for key in ("id", "state", "mode", "reboot_intent", "invocation", "actions", "configuration_revision")]
    from telemetry_reader import selection_revision
    values.append(selection_revision(row["id"]))
    if worker_generation is not None:values.append(worker_generation)
    return hashlib.sha256(packet(values)).hexdigest()


def finish(row,worker_generation=None):
    return row | {"revision": revision(row,worker_generation)}


class Systemd:
    """Fixed argv; caller passes catalog IDs only, never raw unit names."""
    @staticmethod
    def _run(worker, *args, timeout=8):
        if worker not in UNITS:
            raise ValueError("Unknown worker")
        return subprocess.run(
            ["/usr/bin/systemctl", "--no-ask-password", "--no-pager", *args, UNITS[worker]],
            check=True, capture_output=True, text=True, timeout=timeout,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}).stdout

    def show(self, worker):
        raw = self._run(worker, "show", *["--property="+name for name in PROPERTIES])
        fields = {}
        for line in raw.splitlines():
            key, sep, value = line.partition("=")
            if not sep or key not in PROPERTIES or key in fields:
                raise ValueError("Unexpected systemd response")
            fields[key] = value
        if set(fields) != set(PROPERTIES):
            raise ValueError("Incomplete systemd response")
        return fields

    def probe(self,worker):
        if worker not in UNITS:raise ValueError("Unknown worker")
        subprocess.run(["/usr/bin/systemctl","--no-ask-password","--no-pager","start","bot-rpc-probe@"+worker+".service"],check=True,capture_output=True,timeout=30,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"})

    def command(self, worker, action):
        # NetSwap is deliberately excluded from raw start/stop/restart here.
        if worker == NETSWAP or action not in ("start", "stop", "enable", "disable"):
            raise ValueError("Unsupported systemd action")
        self._run(worker, action, timeout=45)


class NetSwapControl:
    """Use existing CLI preflight, mode transition and cooperative controller."""
    def mode(self):
        from dex.netswap import cli
        if not cli.CONFIG.with_name("installed").is_file():
            raise ValueError("Managed installation required")
        return cli.config(cli.CONFIG)[0].mode

    def approved(self):
        from service_setup import BOT
        try:
            return (BOT/"approved-mode").read_text().strip()
        except OSError:
            return None

    def normal_ready(self):
        # The broker has no access to credentials. A previously provisioned
        # root-owned approval must still match the exact shared plan.
        from independent_worker_operator import normal_web_ready
        return normal_web_ready()

    def intent(self):
        from service_setup import STATE
        return (STATE/"running").is_file()

    def independent_plan(self):
        from independent_worker_control import FILE,load
        from dex.netswap import cli
        directory=cli.CONFIG.parent
        if not (directory/FILE).exists():return None
        return load(directory)

    def independent_state(self,worker,host,plan):
        from independent_worker_control import observed
        from independent_worker_operator import routes,directory
        from service_setup import STATE
        if host["state"]!="active":return host["state"]
        try:return observed(directory(),STATE,worker,host["invocation"],
                            state_owner=pwd.getpwnam("metis-bot").pw_uid,routes=routes(worker),require_intent=False)
        except (OSError,ValueError,TypeError,KeyError):
            return "activating" if plan[worker]["run"] else "deactivating"

    def independent_action(self,worker,action):
        from independent_worker_operator import command
        if action=="select_dry_run":return command(worker,"mode","Dry-Run",web=True)
        return command(worker,action,web=True)

    def action(self, action, before):
        # Import only on the fixed NetSwap path. Reentrant shared lock covers
        # this sequence and CLI/Telegram; existing service ownership retained.
        from dex.netswap import cli
        from execution_journal import service_ownership
        import owner_cli
        import metis_telegram as telegram
        from service_setup import BOT, STATE, running, save
        current = before["state"]
        mode = before["mode"]
        if action == "stop":
            if current == "active":
                return telegram.control("stop_bot", request=owner_cli.REQUEST) == "Stopped"
            if current not in ("inactive", "failed"):
                return False
            with service_ownership(STATE):
                if cli.service_state() not in ("inactive", "failed"):
                    return False
                running(STATE, False)
            return True
        if action == "select_dry_run":
            if current not in ("inactive", "failed") or mode != "Normal":
                return False
            with service_ownership(STATE):
                owner_cli.require_stopped()
                owner_cli.commit_stopped_mode(mode, "Dry-Run")
            return True
        # Owner-requested web lifecycle uses the configured mode, but never
        # writes a Normal approval or reads credentials from the broker.
        if mode not in ("Dry-Run","Normal") or self.mode()!=mode:
            return False
        if mode=="Normal":
            if not self.normal_ready():return False
            if action=="restart" and current=="active":
                return telegram.control("restart_bot",request=owner_cli.REQUEST)=="Restarted"
            if action=="start" and current in ("inactive","failed"):
                return telegram.control("start_bot",request=owner_cli.REQUEST)=="Started"
            return False
        if action == "restart" and current == "active":
            if self.approved() != "Dry-Run":
                return False
            return telegram.control("restart_bot", request=owner_cli.REQUEST) == "Restarted"
        if action != "start" or current not in ("inactive", "failed"):
            return False
        with service_ownership(STATE):
            owner_cli.require_stopped()
            owner_cli.prepare_dry_run()
            # No interactive credential setup and no Telegram network request.
            # Existing companion is left alone. Its outage cannot veto Dry-Run.
            owner_cli.approve("Dry-Run")
        return telegram.control("start_bot", request=owner_cli.REQUEST) == "Started"


class Broker:
    def __init__(self, *, system=None, netswap=None, locks=lifecycle_lock, clock=time.time,
                 monotonic=time.monotonic, metadata=None, shared=None):
        self.system = system or Systemd()
        self.netswap = netswap or NetSwapControl()
        self.locks, self.clock, self.monotonic = locks, clock, monotonic
        if metadata is None:
            from settings_store import lifecycle_metadata
            metadata = lifecycle_metadata
        self.metadata=metadata
        if shared is None:
            from shared_control import selected
            shared=selected
        self.shared=shared

    def _shared(self):
        return self.shared() is True

    def _peer_stopped(self):
        try:
            row=self.system.show(QUICKSWAP)
            return (row.get("LoadState")=="loaded" and row.get("ActiveState") in ("inactive","failed")
                    and row.get("MainPID")=="0" and row.get("UnitFileState")=="disabled")
        except Exception:return False

    @contextmanager
    def _lifecycle(self,worker):
        # Both lock in a fixed order even when shared mode is presently off,
        # so a concurrent configuration change cannot redirect a command.
        with ExitStack() as stack:
            for w in ((NETSWAP,QUICKSWAP) if worker in (NETSWAP,QUICKSWAP) else (worker,)):
                stack.enter_context(self.locks(LOCK_DIR/(w+".lock")))
            yield

    def _independent(self):
        if callable(getattr(type(self.netswap),"independent_plan",None)):
            return self.netswap.independent_plan()
        return None

    def _normal_ready(self):
        try:return self.netswap.normal_ready() is True
        except Exception:return False

    def _worker_row(self,row):
        try:plan=self._independent()
        except (ValueError,OSError,TypeError):return finish(unknown(row["id"],"shared_conflict"))
        if plan is None or row["reason"] in ("shared_conflict","unavailable","not_installed","mode_unknown"):
            return finish(row)
        worker=row["id"]
        desired=plan[worker]
        host_state=row["state"]
        state=self.netswap.independent_state(worker,row,plan)
        intent=desired["run"] and row["reboot_intent"] is True
        actions=[]
        if state in ("active","activating","deactivating") or intent:actions.append("stop")
        normal_host=row["mode"]=="Normal"
        normal_ready=self._normal_ready() if normal_host else False
        can_start=(desired["mode"]=="Dry-Run" and (row["mode"]=="Dry-Run" or normal_ready)
                   or desired["mode"]=="Normal" and normal_host and normal_ready)
        if state in ("inactive","failed","active") and can_start:
            actions.append("restart" if state=="active" else "start")
        if state in ("inactive","failed") and desired["mode"]=="Normal":
            actions.append("select_dry_run")
        if state=="unknown":actions=[]
        row.update(state=state,mode=desired["mode"],reboot_intent=intent,
                   pid=row["pid"] if state in ("active","activating","deactivating") else None,
                   uptime_seconds=None,actions=actions,reason="shared_service" if can_start else "normal_cli_required")
        return finish(row,desired["revision"])

    def _snapshot(self, worker, *, host_only=False):
        try:
            shared=worker in (NETSWAP,QUICKSWAP) and self._shared()
        except Exception:return finish(unknown(worker,"shared_conflict"))
        if shared and worker==QUICKSWAP:
            if not self._peer_stopped():return finish(unknown(worker,"shared_conflict"))
            group=self._snapshot(NETSWAP,host_only=True)
            revision,markets=self.metadata(worker)
            row={k:v for k,v in group.items() if k!="revision"}
            row.update(id=worker,configuration_revision=revision,configured_markets=markets,
                       reason="shared_service" if group["reason"]=="available" else group["reason"])
            return self._worker_row(row)
        try:
            data = self.system.show(worker)
        except (OSError, ValueError, subprocess.SubprocessError):
            return finish(unknown(worker, "unavailable"))
        if data.get("LoadState") != "loaded":
            return finish(unknown(worker, "not_installed"))
        state = data.get("ActiveState")
        if state not in STATES or state == "unknown":
            return finish(unknown(worker, "unavailable"))
        invocation = data.get("InvocationID", "")
        invocation = invocation if re.fullmatch(r"[a-f0-9]{32}", invocation) and invocation != "0"*32 else None
        try:
            pid = int(data["MainPID"])
            entered = int(data["ActiveEnterTimestampMonotonic"]) / 1_000_000
            uptime = int(self.monotonic() - entered) if state == "active" and entered > 0 else None
            if pid < 0 or uptime is not None and uptime < 0:
                raise ValueError
        except (KeyError, ValueError, OverflowError):
            return finish(unknown(worker, "unavailable"))
        if state == "active" and (not pid or not invocation):
            return finish(unknown(worker, "unavailable"))
        mode = "Read-only" if worker != NETSWAP else None
        intent = None
        approved = None
        if worker == NETSWAP:
            try:
                mode = self.netswap.mode()
                if mode not in ("Normal", "Dry-Run"):
                    mode = None
                intent = self.netswap.intent()
                approved = self.netswap.approved()
            except Exception:
                # The config is not exposed and errors cannot leak its content.
                mode = None
        else:
            unit_state = data.get("UnitFileState")
            if unit_state in ("enabled", "disabled"):
                intent = unit_state == "enabled"
        actions, reason = [], "available"
        if state in ("inactive", "failed", "active"):
            if worker == NETSWAP:
                if state == "active" or intent is True:
                    actions.append("stop")
                if mode == "Dry-Run":
                    if state != "active":
                        actions.append("start")
                    elif approved == "Dry-Run":
                        actions.append("restart")
                    else:
                        reason = "mode_unknown"
                elif mode == "Normal":
                    if self._normal_ready():
                        actions.append("restart" if state=="active" else "start")
                    else:reason="normal_cli_required"
                    if state != "active":
                        actions.append("select_dry_run")
                else:
                    reason = "mode_unknown"
            elif intent is None:
                reason = "boot_state_unknown"
                if state == "active":
                    actions.append("stop")
            else:
                actions.extend(["stop", "restart"] if state == "active" else ["start"])
                if state != "active" and intent:
                    actions.append("stop")
                actions.append("disable_boot" if intent else "enable_boot")
        else:
            reason = "transitioning"
        if shared and worker==NETSWAP:
            if mode=="Normal" and self._independent() is None:
                actions=[a for a in actions if a not in ("start","restart")]
                reason="normal_cli_required"
            if not self._peer_stopped():
                actions=[a for a in actions if a=="stop"]
                reason="shared_conflict"
            elif reason=="available":
                reason="shared_service"
        config_revision,markets=self.metadata(worker)
        row=dict(id=worker, state=state, mode=mode, observed_at=int(self.clock()),
                 pid=pid or None, uptime_seconds=uptime, reboot_intent=intent,
                 actions=actions, reason=reason, invocation=invocation,
                 configuration_revision=config_revision, configured_markets=markets)
        if shared and not host_only and reason!="shared_conflict":return self._worker_row(row)
        return finish(row)

    def observation_status(self, worker):
        """Read-only telemetry snapshot; polling must not contend with lifecycle locks.

        Reader.live verifies the invocation and revision again after reading state.
        Mutations continue to acquire _lifecycle and revalidate the revision.
        """
        if worker not in UNITS:
            raise ValueError("Unknown worker")
        return self._snapshot(worker)

    def status(self, worker):
        if worker not in UNITS:
            raise ValueError("Unknown worker")
        try:
            with self._lifecycle(worker):
                return self._snapshot(worker)
        except BlockingIOError:
            return finish(unknown(worker, "busy"))
        except OSError:
            return finish(unknown(worker, "unavailable"))

    def _peer_action(self, worker, action, before):
        if action in ("enable_boot", "disable_boot"):
            self.system.command(worker, "enable" if action=="enable_boot" else "disable")
            return True
        if action == "start":
            self.system.command(worker, "start")
            return True
        if action == "stop":
            # Safe stop clears reboot intent; no direct kill or forced signal.
            disabled = True
            if before["reboot_intent"] is not False:
                try:
                    self.system.command(worker, "disable")
                except (OSError, ValueError, subprocess.SubprocessError):
                    disabled = False
            if before["state"] == "active":
                self.system.command(worker, "stop")
            return disabled
        if action == "restart":
            self.system.command(worker, "stop")
            stopped = self.system.show(worker)
            if stopped["ActiveState"] != "inactive" or stopped["Result"] != "success" or stopped["MainPID"] != "0":
                return False
            self.system.command(worker, "start")
            return True
        return False

    def _verified(self, worker, action, before, after):
        if after["state"]=="unknown":
            return False
        managed=worker==NETSWAP or worker==QUICKSWAP and before["mode"] in ("Normal","Dry-Run")
        if action in ("start","restart"):
            return (after["state"] == "active" and after["invocation"] is not None
                    and after["invocation"] != before["invocation"]
                    and (after["mode"] == before["mode"] and after["reboot_intent"] is True
                         if managed else after["reboot_intent"] is before["reboot_intent"]))
        if action == "stop":
            if after["state"] not in ("inactive","failed") or after["pid"] is not None or after["reboot_intent"] is not False:
                return False
            # A stop from active must report a clean exit, not a timed-out kill.
            if before["state"] == "active":
                current = self.system.show(NETSWAP if managed else worker)
                return (after["state"] == "inactive" and current["ActiveState"] == "inactive"
                        and current["MainPID"] == "0" and current["Result"] == "success")
            return True
        if action == "select_dry_run":
            return after["mode"] == "Dry-Run" and after["state"] in ("inactive","failed") and after["reboot_intent"] is False
        if action in ("enable_boot", "disable_boot"):
            return (after["reboot_intent"] is (action=="enable_boot") and
                    after["state"] == before["state"] and after["invocation"] == before["invocation"])
        return False

    def operate(self, worker, action, expected):
        if worker not in UNITS or action not in ACTIONS or not isinstance(expected,str) or not re.fullmatch(r"[a-f0-9]{64}",expected):
            raise ValueError("Invalid operation")
        def outcome(result, status):
            return {"result": result, "worker": status}
        try:
            with self._lifecycle(worker):
                before = self._snapshot(worker)
                if expected != before["revision"] or action not in before["actions"]:
                    return outcome("denied", before)
                try:
                    managed=worker==NETSWAP or worker==QUICKSWAP and before["mode"] in ("Normal","Dry-Run")
                    if managed and self._shared() and (self._independent() is not None or (
                            before["mode"]=="Dry-Run" and callable(getattr(type(self.netswap),"independent_action",None)))):
                        # First operation on an existing Dry-Run installation
                        # creates the per-worker intent instead of starting both.
                        called=self.netswap.independent_action(worker,action)
                        after=self._snapshot(worker)
                        expected="active" if action in ("start","restart") else "inactive"
                        verified=called and after["state"]==expected and after["mode"]==("Dry-Run" if action=="select_dry_run" else before["mode"])
                    else:
                        called = (self.netswap.action(action,before) if managed
                                  else self._peer_action(worker,action,before))
                        after = self._snapshot(worker)
                        verified = called and self._verified(worker,action,before,after)
                except Exception:
                    # No exception, command stdout, config or credentials are returned.
                    return outcome("unverified", self._snapshot(worker))
                return outcome("success" if verified else "unverified", after)
        except BlockingIOError:
            return outcome("busy", finish(unknown(worker,"busy")))
        except OSError:
            return outcome("unavailable", finish(unknown(worker,"unavailable")))

    def dispatch(self, message):
        if not isinstance(message,dict):
            raise ValueError("Invalid request")
        from maintenance_queue import OPS as MAINTENANCE, Queue
        if message.get("action") in MAINTENANCE:return Queue().dispatch(message)
        from operations_reader import OPS as OPERATIONS, Operations
        if message.get("action") in OPERATIONS:return Operations().dispatch(message)
        from finance_reader import OPS as FINANCE_OPS, FinanceReader
        if message.get("action") in FINANCE_OPS:return FinanceReader(self).dispatch(message)
        from telemetry_reader import OPS, Reader
        if message.get("action") in OPS:return Reader(self).dispatch(message)
        from configuration_schema import CONFIG_OPS
        if message.get("action") in CONFIG_OPS:
            from settings_store import SettingsStore
            return SettingsStore(self).dispatch(message)
        if message == {"action":"status_all"}:
            return {"workers":[self.status(w) for w in UNITS]}
        if set(message)=={"action","worker"} and message["action"]=="status":
            return {"worker":self.status(message["worker"])}
        if set(message)=={"action","worker","expected"}:
            return self.operate(message["worker"],message["action"],message["expected"])
        raise ValueError("Invalid request")


def serve_connection(sock, broker, allowed_uid):
    """Kernel peer credentials checked before accepting a bounded request."""
    credentials = sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize("3i"))
    _pid,uid,_gid=struct.unpack("3i",credentials)
    if uid != allowed_uid:
        return
    sock.settimeout(4)
    try:
        request=receive(sock)
        result=broker.dispatch(request)
        sock.sendall(packet(result))
    except (OSError, ValueError, TypeError, KeyError):
        # Client must treat disconnect as ambiguous; never auto-retry mutation.
        return


def main():
    if os.geteuid()!=0:
        raise SystemExit("Require the root-owned systemd broker template")
    # StandardInput=socket, StandardOutput=journal (JSON through socket itself).
    with socket.socket(fileno=0) as connection:
        serve_connection(connection,Broker(),pwd.getpwnam("bot-dashboard").pw_uid)


if __name__=="__main__":
    main()
