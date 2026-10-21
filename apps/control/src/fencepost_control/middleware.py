"""Session cookie parsing + CSRF protection, as one global ASGI middleware.

Every state-changing request (anything but GET/HEAD/OPTIONS/TRACE) that
carries a valid session cookie must

1. come from a trusted origin when the browser says where it comes from
   (``Origin`` against FENCEPOST_CORS_ORIGINS + FENCEPOST_DASHBOARD_URL +
   FENCEPOST_BASE_URL; without ``Origin``, ``Sec-Fetch-Site: cross-site`` is
   refused), and
2. echo the session's CSRF token in ``X-CSRF-Token``. The token is
   HMAC(secret key, session secret): the SPA reads it from the ``fp_csrf``
   cookie (same-site deployments) or ``GET /auth/csrf`` (cross-origin SPA).
   A custom header also forces a CORS preflight, which only trusted origins
   pass.

Not checked: requests without a session cookie (nothing ambient to abuse),
``Authorization: Bearer`` management-token requests (get_actor then ignores
the cookie), and endpoints that authenticate with their own signature or
token — the internal API, the Stripe webhook, Slack interactions and Slack
signed-link confirmations. The pre-session sign-in steps (magic link, sign-up,
link verify, MFA verify) get the Origin/Sec-Fetch-Site check on every request
(against login CSRF) but no token, since a stale cookie must not lock anyone
out. Because this runs for every route, endpoints added later are covered
without opting in.
"""

import hmac

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from fencepost_control.config import Settings
from fencepost_control.services.security import csrf_token_for, read_session

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
CSRF_HEADER = "x-csrf-token"
#: Paths that authenticate with their own signature/token, never the session.
CSRF_EXEMPT_PREFIXES = (
    "/internal/",
    "/webhooks/stripe",
    "/slack/interactions",
    "/slack/action",
    # Low-confidence email buttons: the signed token in the form is the credential.
    "/actions/low-confidence",
    # One-click unsubscribe: the signed address in the URL is the credential.
    "/email/unsubscribe",
    # FakeStripe's hosted pages (dev/test only): the session id in the path is
    # the credential, like Stripe's own pages; the session cookie is never read.
    "/fake-stripe/",
)
#: Sign-in steps a browser may hit with a stale session cookie (and before the
#: SPA knows the session's token): Origin/Sec-Fetch-Site checked, no token.
PRE_AUTH_PATHS = frozenset(
    {
        "/auth/magic-link",
        "/auth/signup",
        "/auth/verify",
        "/auth/verify/preview",
        "/auth/mfa/verify",
        # Opened from the new mailbox, maybe in a browser with another session.
        "/auth/email-change/confirm",
        "/admin/auth/magic-link",
        # Local dev only (404 elsewhere): signs a listed admin straight in.
        "/admin/auth/dev-login",
    }
)


def _refuse(detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail, "code": "csrf"}, status_code=403)


class SessionCsrfMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        settings: Settings = request.app.state.settings
        cookie = request.cookies.get(settings.session_cookie_name)
        session = read_session(settings.secret_key, cookie, settings.session_max_age)
        request.state.session = session

        path = request.url.path
        refusal = None
        if request.method in SAFE_METHODS:
            pass
        elif path in PRE_AUTH_PATHS:
            refusal = self._check_origin(request, settings)
        elif (
            session
            and session.get("sid")
            and not request.headers.get("authorization", "").lower().startswith("bearer ")
            and not path.startswith(CSRF_EXEMPT_PREFIXES)
        ):
            refusal = self._check(request, settings, session["sid"])
        if refusal is not None:
            await refusal(scope, receive, send)
            return
        await self.app(scope, receive, send)

    @staticmethod
    def _check_origin(request: Request, settings: Settings) -> JSONResponse | None:
        origin = request.headers.get("origin")
        if origin:
            if origin.rstrip("/").lower() not in settings.trusted_origins:
                return _refuse("Cross-origin request refused")
        elif request.headers.get("sec-fetch-site", "").lower() == "cross-site":
            return _refuse("Cross-site request refused")
        return None

    @classmethod
    def _check(cls, request: Request, settings: Settings, sid: str) -> JSONResponse | None:
        refusal = cls._check_origin(request, settings)
        if refusal is not None:
            return refusal
        sent = request.headers.get(CSRF_HEADER, "")
        expected = csrf_token_for(settings.secret_key, sid)
        if not sent or not hmac.compare_digest(sent.encode(), expected.encode()):
            return _refuse("CSRF token missing or invalid")
        return None


#: CSP for the control plane's own HTML pages (Slack confirmations, the
#: low-confidence action, unsubscribe, FakeStripe invoices): inline styles
#: only, forms back to this origin, never framed. Pages that need more set
#: their own Content-Security-Policy, which is kept.
HTML_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
#: Swagger/ReDoc (dev/test only) load their assets from a CDN.
_DOCS_PATHS = ("/docs", "/redoc")


class SecurityHeadersMiddleware:
    """nosniff, no framing, no referrer on every response; a CSP on HTML; HSTS over https.

    Headers a route already set win (``setdefault``).
    """

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.hsts = settings.base_url.startswith("https://")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        docs = scope.get("path", "").startswith(_DOCS_PATHS)

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "no-referrer")
                if self.hsts:
                    headers.setdefault("Strict-Transport-Security", "max-age=31536000")
                html = headers.get("content-type", "").startswith("text/html")
                if html and not docs:
                    headers.setdefault("Content-Security-Policy", HTML_CSP)
            await send(message)

        await self.app(scope, receive, send_with_headers)
