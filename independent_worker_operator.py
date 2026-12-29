"""Root-local independent worker commands; Normal still needs host approval."""
import json
import pwd
import subprocess
from time import monotonic,sleep

import owner_cli as owner
from control_protocol import NETSWAP,QUICKSWAP
from independent_worker_control import FILE,WORKERS,load,changed,observed
from service_setup import SetupError,save


def config_mode():
    return owner.cli.config(owner.cli.CONFIG)[0].mode


def directory():
    return owner.cli.CONFIG.parent


TRIAL_DROPIN="/etc/systemd/system/metis-bot.service.d/99-trial-safety.conf"


def normal_web_ready():
    """Saved Normal authority only; never grant it from the web broker."""
    from pathlib import Path
    from shared_control import approved
    try:
        # lstat fails closed on an inaccessible path; do not bypass the trial.
        try:
            Path(TRIAL_DROPIN).lstat()
            return False
        except FileNotFoundError:pass
        if config_mode()!="Normal":return False
        if owner.shared_selected():return approved(directory(),"Normal")
        return (directory()/"approved-mode").read_text().strip()=="Normal"
    except Exception:return False


def persist(data):
    path=directory()/FILE
    save(path,json.dumps(data),group=owner.cli.CONFIG.stat().st_gid)


def invocation():
    return subprocess.run(["/usr/bin/systemctl","--no-pager","show","-p","InvocationID","--value","metis-bot.service"],
                          check=True,capture_output=True,text=True,timeout=8).stdout.strip()


def routes(worker):
    if worker==QUICKSWAP:return ("ORBS/USDC.e",)
    settings=owner.cli.config(owner.cli.CONFIG)[0]
    return ("METIS","METIS/m.USDC") if settings.usdc is not None else ("METIS",)


def status(worker):
    active=owner.cli.service_state()=="active"
    row=load(directory(),default=active)[worker]
    if not active:return row,"inactive"
    try:
        actual=observed(directory(),owner.STATE,worker,invocation(),
                        state_owner=pwd.getpwnam("metis-bot").pw_uid,routes=routes(worker),require_intent=False)
    except Exception:actual="unverified"
    return row,actual


def wait(worker,revision,timeout=35):
    end=monotonic()+timeout
    while monotonic()<end:
        row,state=status(worker)
        if row["revision"]!=revision:return False
        if state==("active" if row["run"] else "inactive"):return True
        sleep(.25)
    return False


def command(worker,action,mode=None,*,web=False):
    if worker not in WORKERS:raise ValueError("Unknown Worker")
    if web and action=="mode" and mode!="Dry-Run":raise SetupError("Normal selection requires local CLI.")
    # Serialize command transitions, not cycle execution. Keep the same fixed
    # reentrant lifecycle fence across a possible host start and verification.
    from lifecycle_lock import lifecycle_lock
    with lifecycle_lock():
        return _command(worker,action,mode,web=web)


def _command(worker,action,mode,*,web):
    with owner.cli.operator_lock():
        active=owner.cli.service_state()
        if active not in ("active","inactive","failed"):raise SetupError("Service state not verified.")
        if config_mode()=="Normal" and active=="active" and not (directory()/FILE).exists():
            raise SetupError("Safely stop the legacy shared Normal host once before adopting independent control.")
        plan=load(directory(),default=active=="active")
        if web and action in ("start","restart") and config_mode()=="Normal" and not normal_web_ready():
            raise SetupError("Provision and approve Normal locally once; no command sent.")
        if web and action in ("start","restart") and active!="active":
            # Never revive another Worker's stale run intent on host start.
            plan={w:(r if w==worker else r|{"run":False}) for w,r in plan.items()}
        if action=="mode" and active!="active":
            plan=plan|{worker:plan[worker]|{"run":False}}
        if action in ("start","restart") and plan[worker]["mode"]=="Normal" and config_mode()!="Normal":
            raise SetupError("Normal capability has not been provisioned and approved for the shared host. No command sent.")
        if action=="mode" and active=="active":
            _,actual=status(worker)
            if actual!="inactive":raise SetupError("Stop this Worker and verify its cycle has ended first.")
        # Restart must verify the old cycle and any outstanding transaction
        # have drained before a fresh generation is allowed. No host stop.
        restart_active=action=="restart" and active=="active" and plan[worker]["run"]
        try:next_plan=changed(plan,worker,"stop" if restart_active else action,mode)
        except ValueError as error:raise SetupError(str(error)) from None
        persist(next_plan)
        revision=next_plan[worker]["revision"]
    if restart_active:
        if not wait(worker,revision):
            print("Restart not completed: previous cycle or reconciliation still pending. No new start sent.")
            return False
        with owner.cli.operator_lock():
            plan=load(directory())
            if plan[worker]["revision"]!=revision or owner.cli.service_state()!="active":
                raise SetupError("Worker state changed; do not retry blindly.")
            next_plan=changed(plan,worker,"start")
            persist(next_plan)
            revision=next_plan[worker]["revision"]
    if action in ("start","restart") and active!="active":
        # Owner start revalidates the normal existing group approval and paper
        # inventory, preserving the explicit independent plan.
        if web:
            # Reuse the fixed start path; no interactive credentials or
            # Telegram setup from a web process.
            with owner.cli.operator_lock():
                owner.require_stopped()
                from execution_journal import service_ownership
                with service_ownership(owner.STATE):
                    if config_mode()=="Normal":
                        if not normal_web_ready():raise SetupError("Normal approval unavailable.")
                    else:
                        owner.prepare_dry_run()
                        owner.approve("Dry-Run")
            owner.telegram.control("start_bot",request=owner.REQUEST)
        else:owner.action("start",preserve_dry_workers=True)
    if action=="mode":
        if active=="active" and not wait(worker,revision):
            print("Mode saved, but Worker acknowledgement not verified. Check Status.")
            return False
        print(f"Mode saved for this Worker: {mode}. No Worker started.")
        return True
    if not wait(worker,revision):
        print("Worker outcome not verified; check Status. Do not retry blindly.")
        return False
    if action=="stop":
        from lifecycle_lock import lifecycle_lock
        with lifecycle_lock():
            data=load(directory())
            # Last Worker stopped: stop the now-idle host cooperatively. A
            # concurrent start cannot interleave with this check.
            if not any(row["run"] for row in data.values()) and owner.cli.service_state()=="active":
                owner.action("stop")
    print(f"{action} verified for this Worker only.")
    return True


def group_start():
    """Explicit overall Start enables selected workers supported by the host."""
    if not owner.shared_selected():return
    path=directory()/FILE
    if not path.exists():return
    data=load(directory())
    for worker in WORKERS:
        if data[worker]["mode"]=="Dry-Run" or config_mode()=="Normal":data=changed(data,worker,"start")
    persist(data)

def group_stop():
    if not owner.shared_selected() or not (directory()/FILE).exists():return
    data=load(directory())
    for worker in WORKERS:data=changed(data,worker,"stop")
    persist(data)
