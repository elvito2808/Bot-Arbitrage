"""Local web foundation. F01 deliberately cannot read or execute trading operations."""
import hmac

from fastapi import FastAPI, Request, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from .auth import AuthStore, csrf, valid_token
from .registry import PANELS, worker_catalog
from .settings import Settings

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


def create_app(settings=None, *, clock=None):
    settings = settings or Settings.from_env()
    args = {} if clock is None else {"clock": clock}
    store = AuthStore(settings.state, settings.idle_seconds, settings.absolute_seconds, **args)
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
        return {"status": "ok", "phase": "F01", "engine_connected": False}

    @app.post(API + "/auth/login")
    def login(data: Login, request: Request, response: Response):
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "JSON required")
        result, token = store.login(data.username, data.password, request.cookies.get(settings.cookie))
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

    @app.get(API + "/panels")
    def panels(request: Request):
        require_session(request)
        return [{"id": item, "label": label} for item, label in PANELS]

    @app.get(API + "/workers")
    def workers(request: Request):
        require_session(request)
        return worker_catalog()

    @app.get(API + "/overview")
    def overview(request: Request):
        require_session(request)
        return {"workers": worker_catalog(), "observed_at": None, "running_count": None,
                "balances": None, "opportunities": None, "trades": None, "engine_connected": False}

    @app.get(API + "/workers/{worker_id}")
    def worker(worker_id: str, request: Request):
        require_session(request)
        for item in worker_catalog():
            if item["id"] == worker_id:
                return item
        raise HTTPException(404, "Unknown worker")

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
