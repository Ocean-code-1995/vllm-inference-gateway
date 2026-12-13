"""Operator session cookies, federated login and browser request guards."""

import secrets
import time
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from inference_gateway.access.store import record_event
from inference_gateway.identity.provider import Provider, Role, oidc_client
from inference_gateway.identity.sessions import Session


def establish(
    response: Response,
    sessions: dict[str, Session],
    previous: str,
    actor: str,
    role: Role,
    lifetime: int = 1800,
) -> None:
    """Rotate the session and set a path-limited HTTPS cookie.

    Args:
        response: Browser response receiving the cookie.
        sessions: In-memory session registry.
        previous: Session to invalidate.
        actor: Authenticated identity.
        role: Authorized role.
        lifetime: Number of seconds before session expiry.
    Returns:
        None after storing server-side session state.
    """
    sessions.pop(previous, None)
    sid = secrets.token_urlsafe(32)
    sessions[sid] = Session(
        actor, role, time.monotonic() + lifetime, secrets.token_urlsafe(32)
    )
    response.set_cookie(
        "gateway_operator",
        sid,
        max_age=lifetime,
        secure=True,
        httponly=True,
        samesite="strict",
        path="/manage",
    )


def install_sso(
    app: FastAPI, provider: Provider, sessions: dict[str, Session], directory: Path
) -> None:
    """Register authorization code login with PKCE and no password fallback.

    Args:
        app: Restricted management listener.
        provider: Customer OIDC configuration.
        sessions: Server-side session registry.
        directory: Restricted access and audit store.
    Returns:
        None after installing the login and callback endpoints.
    """
    routes = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/manage/oidc", routes)
    callback = provider.origin + "/manage/oidc/callback"
    routes.add_middleware(
        SessionMiddleware,
        secret_key=secrets.token_urlsafe(48),
        session_cookie="gateway_flow",
        path="/manage/oidc",
        max_age=300,
        https_only=True,
        same_site="lax",
    )
    client = oidc_client(provider)
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}

    @routes.get("/login")
    async def login(request: Request) -> Response:
        """Start a five-minute login transaction.

        Args:
            request: Browser request initiating SSO.
        Returns:
            A redirect to the configured authorization endpoint.
        """
        request.session.clear()
        params = {"acr_values": provider.required_acr} if provider.required_acr else {}
        response = await client.authorize_redirect(request, callback, **params)
        response.headers.update(headers)
        return response

    @routes.get("/callback")
    async def complete(request: Request) -> Response:
        """Verify the code exchange and retain only the operator identity.

        Args:
            request: Browser callback with state bound to the signed flow cookie.
        Returns:
            Redirect to the console or a generic failure without provider details.
        """
        try:
            token = await client.authorize_access_token(request, leeway=10)
            claims = token["userinfo"]
            if not token.get("id_token") or not claims.get("nonce"):
                raise ValueError("ID token required.")
            actor, role = provider.identify(claims)
            lifetime = min(1800, int(claims["exp"] - time.time()))
            if lifetime <= 0:
                raise ValueError("Expired identity.")
        except Exception:
            return Response(
                "Operator sign-in failed. Check provider access and retry.",
                status_code=403,
                headers=headers,
            )
        finally:
            request.session.clear()
        await run_in_threadpool(
            record_event, directory, actor, "login", role, "success"
        )
        response = RedirectResponse(
            "/console/api-keys", status_code=303, headers=headers
        )
        establish(
            response,
            sessions,
            request.cookies.get("gateway_operator", ""),
            actor,
            role,
            lifetime,
        )
        return response


@dataclass(frozen=True)
class OperatorGuard:
    """Share one session registry and origin policy across operator routes."""

    origin: str
    sessions: dict[str, Session]

    def verify_write(self, request: Request) -> None:
        """Restrict browser mutations before accepting any body.

        Args:
            request: Incoming management request.
        Returns:
            None for a bounded same-origin JSON request.
        """
        if (
            request.headers.get("origin") != self.origin
            or request.headers.get("content-type") != "application/json"
        ):
            raise HTTPException(403)
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 6 or int(size) > 65536:
            raise HTTPException(413)

    def current(self, request: Request) -> Session:
        """Resolve the current operator, expiring stale sessions.

        Args:
            request: Browser request carrying the session cookie.
        Returns:
            A valid session or a 401 error.
        """
        now = time.monotonic()
        for sid in [k for k, v in self.sessions.items() if v.expires <= now]:
            del self.sessions[sid]
        session = self.sessions.get(request.cookies.get("gateway_operator", ""))
        if session is None:
            raise HTTPException(401)
        return session

    async def authorize(self, request: Request) -> Session:
        """Check session, origin and CSRF before dispatching a protected operation.

        Args:
            request: Authenticated request, optionally with a JSON body.
        Returns:
            Session rechecked after reading a potentially slow upload.
        """
        session = self.current(request)
        if request.method == "POST":
            self.verify_write(request)
            if request.headers.get("x-csrf-token") != session.csrf:
                raise HTTPException(403)
            await request.body()
            self.current(request)
        return session
