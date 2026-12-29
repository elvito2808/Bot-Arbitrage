"""Authenticated dashboard; lifecycle only through an optional restricted control broker."""
import hmac
from typing import Literal

from fastapi import FastAPI, Request, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from .auth import AuthStore, csrf, valid_token
from .registry import PANELS, worker_catalog
from .settings import Settings
from .control import DisabledControl, UnixControl
from control_protocol import UNITS
from configuration_schema import SCOPES, HEX, validate
from .configuration import unavailable as config_unavailable

MAX_BODY = 8192
API = "/api/v1"


class SecurityMiddleware:
    """Bound JSON request bodies before parsing; reject cross-origin unsafe requests."""
    def __init__(self, app, origin):
        self.app, self.origin = app, origin

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", ()))
        method = scope["method"]
        async def secured(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", []).extend([
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (b"content-security-policy", b"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'"),
                ])
                if self.origin.startswith("https://"):
                    message["headers"].append((b"strict-transport-security", b"max-age=31536000"))
            await send(message)

        if method not in ("GET", "HEAD", "OPTIONS"):
            if headers.get(b"origin") != self.origin.encode("ascii"):
                await JSONResponse({"detail": "Origin denied"}, status_code=403)(scope, receive, secured)
                return
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > MAX_BODY:
                    await JSONResponse({"detail": "Request too large"}, status_code=413)(scope, receive, secured)
                    return
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
            original_receive = receive
            replayed = False
            async def receive():
                nonlocal replayed
                if replayed:
                    return await original_receive()
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
        await self.app(scope, receive, secured)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256, repr=False)
    otp: str | None = Field(default=None, pattern=r"^[0-9]{6}$", repr=False)

class Reauth(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    password: str = Field(min_length=1, max_length=256, repr=False)
    otp: str | None = Field(default=None, pattern=r"^[0-9]{6}$", repr=False)


class ConfigSave(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected: str = Field(pattern=r"^[a-f0-9]{64}$")
    values: dict[str, str | int | bool | None]

class ConfigVersion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected: str = Field(pattern=r"^[a-f0-9]{64}$")
    version: str = Field(pattern=r"^[a-f0-9]{64}$")

class ConfigBackup(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected: str = Field(pattern=r"^[a-f0-9]{64}$")


class MaintenanceRequest(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    expected:str=Field(pattern=r"^[a-f0-9]{64}$")
    operation:Literal["check","test","backup","recover","activate","rollback"]
    target:str|None=None

class MaintenanceCancel(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    expected:str=Field(pattern=r"^[a-f0-9]{64}$")

class NotificationSave(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    expected:str=Field(pattern=r"^[a-f0-9]{64}$")
    policy:dict

class NotificationTest(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    expected:str=Field(pattern=r"^[a-f0-9]{64}$")

class WorkerAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["start","stop","restart","enable_boot","disable_boot","select_dry_run"]
    expected: str = Field(pattern=r"^[a-f0-9]{64}$", min_length=64, max_length=64)


class ConnectionProbe(BaseModel):
    model_config=ConfigDict(extra="forbid")


class ConnectionSelect(BaseModel):
    model_config=ConfigDict(extra="forbid")
    slot: Literal["primary","backup"]
    expected: str = Field(pattern=r"^[a-f0-9]{64}$",min_length=64,max_length=64)
    selection_revision: str = Field(pattern=r"^[a-f0-9]{64}$",min_length=64,max_length=64)


def create_app(settings=None, *, clock=None, control=None):
    settings = settings or Settings.from_env()
    args = {} if clock is None else {"clock": clock}
    store = AuthStore(settings.state, settings.idle_seconds, settings.absolute_seconds, require_mfa=settings.require_mfa, **args)
    manager = control if control is not None else (UnixControl() if settings.control_enabled else DisabledControl())
    app = FastAPI(title="Bot-Arbitrage Dashboard", docs_url=None, redoc_url=None, openapi_url=None,
                  debug=False)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[settings.host])
    app.add_middleware(SecurityMiddleware, origin=settings.origin)

    @app.exception_handler(RequestValidationError)
    async def invalid(_request, _exc):
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    def require_session(request):
        token = request.cookies.get(settings.cookie)
        session = store.session(token)
        if session is None:
            raise HTTPException(401, "Authentication required")
        return token, session

    def require_csrf(request):
        token, session = require_session(request)
        supplied = request.headers.get("x-csrf-token", "")
        if not valid_token(token) or not hmac.compare_digest(supplied.encode(), csrf(token).encode()):
            raise HTTPException(403, "CSRF token denied")
        return token, session

    @app.get(API + "/health")
    def health():
        return {"status": "ok", "phase": "F08", "engine_connected": False}

    @app.post(API + "/auth/login")
    def login(data: Login, request: Request, response: Response):
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "JSON required")
        result, token = store.login(data.username, data.password, request.cookies.get(settings.cookie), otp=data.otp)
        if result == "limited":
            raise HTTPException(429, "Too many login attempts", headers={"Retry-After": "300"})
        if result != "success":
            raise HTTPException(401, "Invalid credentials")
        response.set_cookie(settings.cookie, token, httponly=True, secure=settings.secure,
                            samesite="strict", path="/", max_age=settings.absolute_seconds)
        return store.session(token)

    @app.get(API + "/auth/session")
    def session(request: Request):
        return require_session(request)[1]

    @app.post(API + "/auth/logout")
    def logout(request: Request, response: Response):
        token, _ = require_csrf(request)
        store.logout(token)
        response.delete_cookie(settings.cookie, path="/", secure=settings.secure,
                               httponly=True, samesite="strict")
        return {"status": "signed_out"}

    # Compatibility endpoint; operations no longer require a separate re-verification.
    @app.post(API + "/auth/reauth")
    def reauth(data: Reauth, request: Request):
        token, _ = require_csrf(request)
        result = store.reauth(token,data.password,data.otp)
        if result == "limited":
            raise HTTPException(429,"Too many verification attempts",headers={"Retry-After":"300"})
        if result != "success":
            raise HTTPException(401,"Invalid credentials")
        return require_session(request)[1]

    @app.get(API + "/auth/sessions")
    def sessions(request: Request):
        token,_=require_session(request)
        return {"sessions":store.sessions(token)}

    @app.post(API + "/auth/sessions/revoke-others")
    def revoke_others(request: Request):
        token,_=require_csrf(request)
        if not store.revoke(token):
            raise HTTPException(401,"Authentication required")
        return {"status":"revoked"}

    @app.post(API + "/auth/sessions/{session_id}/revoke")
    def revoke_session(session_id: str,request: Request):
        token,_=require_csrf(request)
        if len(session_id)!=64 or any(c not in "0123456789abcdef" for c in session_id):
            raise HTTPException(404,"Unknown session")
        if not store.revoke(token,session_id):
            raise HTTPException(401,"Authentication required")
        return {"status":"revoked"}

    @app.get(API + "/panels")
    def panels(request: Request):
        require_session(request)
        return [{"id": item, "label": label} for item, label in PANELS]

    def observations():
        connected, observed = manager.statuses()
        return connected, worker_catalog(observed)

    @app.get(API + "/workers")
    def workers(request: Request):
        require_session(request)
        return observations()[1]

    @app.get(API + "/overview")
    def overview(request: Request):
        require_session(request)
        connected, workers = observations()
        complete = all(w["state"]!="unknown" and w["observed_at"] is not None for w in workers)
        return {"workers": workers,
                "observed_at": min(w["observed_at"] for w in workers) if complete else None,
                "running_count": sum(w["state"]=="active" for w in workers) if complete else None,
                "balances": None, "opportunities": None, "trades": None, "engine_connected": False,
                "control_connected": connected}

    @app.get(API + "/workers/{worker_id}")
    def worker(worker_id: str, request: Request):
        require_session(request)
        if worker_id not in UNITS:
            raise HTTPException(404, "Unknown worker")
        return next(w for w in observations()[1] if w["id"]==worker_id)

    @app.post(API + "/workers/{worker_id}/actions")
    def worker_action(worker_id: str, data: WorkerAction, request: Request):
        require_csrf(request)
        if worker_id not in UNITS:
            raise HTTPException(404, "Unknown worker")
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "JSON required")
        # If audit storage is unavailable, no mutation is sent.
        try:
            store.record_operation(worker_id,data.action,"requested")
        except Exception:
            raise HTTPException(503,"Audit unavailable; operation not sent") from None
        response = manager.operate(worker_id,data.action,data.expected)
        result = response["result"]
        try:
            store.record_operation(worker_id,data.action,result)
        except Exception:
            # Operation may have happened. Never suggest resending it.
            raise HTTPException(503,"Operation outcome audit unavailable; refresh status") from None
        return JSONResponse(response,status_code=200 if result=="success" else
                            409 if result in ("denied","busy") else 503)

    def config_scope(scope):
        if scope not in SCOPES:
            raise HTTPException(404,"Unknown configuration scope")

    def config_response(message):
        try:
            response=manager.configuration(message)
            result=response["result"]
        except Exception:
            response=config_unavailable("unverified")
            result="unverified"
        return response,result

    def send_config(message, mutation=False):
        scope,action=message["scope"],message["action"]
        if mutation:
            try: store.record_configuration(scope,action,"requested")
            except Exception:
                raise HTTPException(503,"Audit unavailable; operation not sent") from None
        response,result=config_response(message)
        if mutation:
            try: store.record_configuration(scope,action,result)
            except Exception:
                raise HTTPException(503,"Outcome audit unavailable; refresh configuration") from None
        return JSONResponse(response,status_code=200 if result=="success" else
            409 if result in ("denied","busy") else 422 if result=="invalid" else 503)

    @app.get(API+"/configuration/{scope}")
    def configuration(scope: str, request: Request, page:int=0):
        require_session(request)
        config_scope(scope)
        if not 0<=page<50: raise HTTPException(422,"Invalid history page")
        return send_config(dict(action="config_get",scope=scope,page=page))

    @app.get(API+"/configuration/{scope}/versions/{version}")
    def configuration_version(scope: str, version: str, request: Request):
        require_session(request)
        config_scope(scope)
        if not HEX.fullmatch(version): raise HTTPException(422,"Invalid version")
        return send_config(dict(action="config_version",scope=scope,version=version))

    def configuration_mutation(scope,request,action,data):
        require_csrf(request)
        config_scope(scope)
        if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json":
            raise HTTPException(415,"JSON required")
        values=data.model_dump()
        if action=="config_save":
            try: values["values"]=validate(scope,values["values"])
            except (ValueError,TypeError):
                raise HTTPException(422,"Invalid configuration values") from None
        return send_config(dict(action=action,scope=scope,**values),mutation=True)

    @app.post(API+"/configuration/{scope}/save")
    def configuration_save(scope:str,data:ConfigSave,request:Request):
        return configuration_mutation(scope,request,"config_save",data)

    @app.post(API+"/configuration/{scope}/restore")
    def configuration_restore(scope:str,data:ConfigVersion,request:Request):
        return configuration_mutation(scope,request,"config_restore",data)

    @app.post(API+"/configuration/{scope}/backup")
    def configuration_backup(scope:str,data:ConfigBackup,request:Request):
        return configuration_mutation(scope,request,"config_backup",data)

    def telemetry(message):
        try:return manager.telemetry(message)
        except Exception:return {"result":"unavailable"}

    def live_worker(worker):
        if worker not in UNITS:raise HTTPException(404,"Unknown worker")

    def live_response(message,mutation=False):
        worker,action=message["worker"],message["action"]
        if mutation:
            try:store.record_connection(worker,action,"requested")
            except Exception:raise HTTPException(503,"Audit unavailable; operation not sent") from None
        response=telemetry(message)
        result=response["result"]
        if mutation:
            try:store.record_connection(worker,action,result)
            except Exception:raise HTTPException(503,"Outcome audit unavailable; refresh status") from None
        return JSONResponse(response,status_code=200 if result=="success" else 409 if result in ("denied","busy") else 503)

    @app.get(API+"/live/{worker}")
    def live(worker:str,request:Request):
        require_session(request)
        live_worker(worker)
        return live_response(dict(action="live_get",worker=worker))

    @app.get(API+"/logs/{worker}")
    def live_logs(worker:str,request:Request,page:int=0,limit:int=40):
        require_session(request)
        live_worker(worker)
        if not 0<=page<=3 or limit not in (20,40) or limit==20 and page!=0:raise HTTPException(422,"Invalid history page")
        message=dict(action="live_logs",worker=worker,page=page)
        if limit==20:message["limit"]=20
        return live_response(message)

    def connection_mutation(worker,request,action,values):
        require_csrf(request)
        live_worker(worker)
        if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json":
            raise HTTPException(415,"JSON required")
        return live_response(dict(action=action,worker=worker,**values),mutation=True)

    @app.post(API+"/connections/{worker}/probe")
    def connection_probe(worker:str,data:ConnectionProbe,request:Request):
        return connection_mutation(worker,request,"connection_probe",data.model_dump())

    @app.post(API+"/connections/{worker}/select")
    def connection_select(worker:str,data:ConnectionSelect,request:Request):
        return connection_mutation(worker,request,"connection_select",data.model_dump())

    def finance_response(message):
        from .finance import validate as validate_finance
        try:response=validate_finance(message,manager.finance(message))
        except Exception:response={"result":"unavailable"}
        return JSONResponse(response,status_code=200 if response["result"]=="success" else 503)

    @app.get(API+"/finance/live")
    def finance_live(request:Request):
        require_session(request)
        return finance_response({"action":"finance_live"})

    @app.get(API+"/finance/balances")
    def finance_balances(request:Request,mode:Literal["Dry-Run","Normal"],page:int=0):
        require_session(request)
        if not 0<=page<=5:raise HTTPException(422,"Invalid history page")
        return finance_response(dict(action="balance_history",mode=mode,page=page))

    @app.get(API+"/finance/latest-balance")
    def finance_latest_balance(request:Request,mode:Literal["Dry-Run","Normal"]):
        require_session(request)
        return finance_response(dict(action="latest_balance",mode=mode))

    @app.get(API+"/finance/summary")
    def finance_summary(request:Request,mode:Literal["Dry-Run","Normal"],completed:bool=False):
        require_session(request)
        return finance_response(dict(action="completed_trade_summary" if completed else "trade_summary",mode=mode))

    @app.get(API+"/finance/trades")
    def finance_trades(request:Request,mode:Literal["Dry-Run","Normal"],
          route:Literal["all","m.USDT","m.USDC","USDC.e"]="all",
          state:Literal["all","ACTIVE","COMPLETE","FIRST_FAILED","ABORTED","FAILED","INCOMPLETE_FINAL","INCOMPLETE"]="all",
          before:int|None=None,since:str|None=None,until:str|None=None):
        require_session(request)
        from datetime import date
        try:
            for d in (since,until):
                if d is not None and (len(d)!=10 or date.fromisoformat(d).isoformat()!=d):raise ValueError()
            if since and until and since>until or before is not None and not 1<=before<=2**53-1:raise ValueError()
        except ValueError:raise HTTPException(422,"Invalid history filter") from None
        return finance_response(dict(action="trade_history",mode=mode,route=route,state=state,before=before,since=since,until=until))

    def operations(message,mutation=False):
        from .operations import validate as validate_ops
        action=message["action"]
        if mutation:
            try:store.record_notification(action,"requested")
            except Exception:raise HTTPException(503,"Audit unavailable; operation not sent") from None
        try:response=validate_ops(message,manager.operations(message))
        except Exception:response={"result":"unavailable"}
        result=response["result"]
        if mutation:
            try:store.record_notification(action,result)
            except Exception:raise HTTPException(503,"Outcome audit unavailable; refresh notifications") from None
        return JSONResponse(response,status_code=200 if result=="success" else 409 if result in ("denied","busy") else 503)

    @app.get(API+"/notifications")
    def notifications(request:Request):
        require_session(request)
        return operations({"action":"notifications_get"})

    @app.post(API+"/notifications/save")
    def notification_save(data:NotificationSave,request:Request):
        require_csrf(request)
        if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json":raise HTTPException(415,"JSON required")
        from notification_schema import policy
        try:policy(data.policy)
        except (ValueError,TypeError):raise HTTPException(422,"Invalid notification settings") from None
        return operations(dict(action="notifications_save",**data.model_dump()),True)

    @app.post(API+"/notifications/test")
    def notification_test(data:NotificationTest,request:Request):
        require_csrf(request)
        if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json":raise HTTPException(415,"JSON required")
        return operations(dict(action="notifications_test",**data.model_dump()),True)

    @app.get(API+"/system")
    def system_monitor(request:Request):
        require_session(request)
        return operations({"action":"system_monitor"})

    def maintenance(message,mutation=None):
        from .maintenance import validate as validate_maintenance
        if mutation:
            try:store.record_maintenance(mutation,"requested")
            except Exception:raise HTTPException(503,"Audit unavailable; request not sent") from None
        try:response=validate_maintenance(message,manager.maintenance(message))
        except Exception:response={"result":"unavailable"}
        result=response["result"]
        if mutation:
            try:store.record_maintenance(mutation,result)
            except Exception:raise HTTPException(503,"Outcome audit unavailable; refresh status") from None
        return JSONResponse(response,status_code=200 if result=="success" else 409 if result in ("denied","busy") else 503)

    @app.get(API+"/maintenance")
    def maintenance_get(request:Request):
        require_session(request)
        return maintenance({"action":"maintenance_get"})

    @app.post(API+"/maintenance/request")
    def maintenance_request(data:MaintenanceRequest,request:Request):
        require_csrf(request)
        if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json":raise HTTPException(415,"JSON required")
        from maintenance_schema import target
        try:target(data.operation,data.target)
        except (ValueError,TypeError):raise HTTPException(422,"Invalid maintenance target") from None
        return maintenance(dict(action="maintenance_request",**data.model_dump()),data.operation)

    @app.post(API+"/maintenance/cancel")
    def maintenance_cancel(data:MaintenanceCancel,request:Request):
        require_csrf(request)
        if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json":raise HTTPException(415,"JSON required")
        return maintenance(dict(action="maintenance_cancel",**data.model_dump()),"cancel")

    @app.get(API + "/audit")
    def audit(request: Request):
        require_session(request)
        return {"events": store.audit()}

    # Mount only compiled static assets and exact registered panel routes. No arbitrary paths.
    dist = settings.dist
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets", follow_symlink=False), name="assets")

    def index():
        if not (dist / "index.html").is_file():
            raise HTTPException(503, "Dashboard frontend has not been built")
        return FileResponse(dist / "index.html")

    app.add_api_route("/", index, methods=["GET"], include_in_schema=False)
    for path, _label in PANELS:
        app.add_api_route("/" + path, index, methods=["GET"], name="panel_" + path, include_in_schema=False)
    return app
