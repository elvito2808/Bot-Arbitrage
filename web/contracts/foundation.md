# F01 implemented API (all other F00 endpoints remain planned)

Prefix: /api/v1. Same-origin JSON. Public GET /health exposes only dashboard
foundation health, not engine operating status. No arbitrary callbacks.
Routes with session required: GET /auth/session, /panels, /workers,
 /workers/{id}, /overview, /audit. POST /auth/login requires exact Origin;
 POST /auth/logout requires session, exact Origin and X-CSRF-Token from
 /auth/session. Session cookie is HttpOnly, SameSite=Strict, path=/, Secure
 for HTTPS. CSRF token is derived in memory from random session token, never
 durable in browser localStorage. Expired/revoked sessions return 401.
404 unknown route/worker; 403 origin/host/CSRF failures (invalid Host 400);
413 oversized body; 422 generic schema failure; 429 rate limit with Retry-After.
Unknown financial or runtime data is returned null. No control routes exist.
GET /api/v1/overview contains worker catalog, engine_connected=false, and
null for running_count, balances, opportunities, trades and observed_at.
Every UI path maps to static entrypoint; no catch-all API route or Analytics.
