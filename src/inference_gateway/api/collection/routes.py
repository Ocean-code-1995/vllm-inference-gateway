"""Recipient page, identity callback and explicit one-time claims."""

import re
import sqlite3
import time
from collections import deque
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from inference_gateway.access.invitations import collect, digest
from inference_gateway.identity.provider import Provider, oidc_client

HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'",
    "X-Content-Type-Options": "nosniff",
}


def register_routes(
    app: FastAPI,
    root: Path,
    origin: str,
    provider: Provider | None,
    endpoint: str | None,
) -> None:
    """Register recipient handlers with state local to this application.

    Args:
        app: Isolated recipient application.
        root: Installation with UI assets and access store.
        origin: Trusted collection origin.
        provider: Identity authority for managed sites.
        endpoint: Approved consumer-facing URL.
    Returns:
        None after registering the page, callback and exchange endpoints.
    """
    ui = root / "ui/dist"
    attempts: deque[float] = deque()
    if provider:
        client = oidc_client(provider)

    @app.get("/")
    async def index() -> Response:
        """Serve the standalone collection view without embedding a secret.

        Returns:
            Non-cacheable HTML loading assets from the recipient origin.
        """
        html = (
            (ui / "index.html")
            .read_text()
            .replace("/console/assets/", "/collect/assets/")
        )
        return HTMLResponse(
            html.replace("<head>", '<head><meta name="collection-page">'),
            headers=HEADERS,
        )

    @app.get("/callback")
    async def callback(request: Request) -> Response:
        """Bind the verified subject to the original link for at most five minutes.

        Args:
            request: Authorization code and signed flow cookie.
        Returns:
            Redirect to the isolated page or an opaque sign-in failure.
        """
        if not provider:
            return Response(status_code=404)
        try:
            verifier = request.session["pending"]
            token = await client.authorize_access_token(request, leeway=10)
            claims = token["userinfo"]
            sub = claims["sub"]
            if (
                not token.get("id_token")
                or not claims.get("nonce")
                or claims["iss"] != provider.issuer
                or not isinstance(sub, str)
                or not sub
                or not sub.isprintable()
                or (
                    provider.required_acr and claims.get("acr") != provider.required_acr
                )
            ):
                raise ValueError("Invalid identity")
            request.session.clear()
            request.session.update(
                verifier=verifier,
                actor=provider.issuer + "#" + sub,
                until=min(int(claims["exp"]), int(time.time()) + 300),
            )
        except Exception:
            request.session.clear()
            return Response(
                "Sign-in failed. Reopen the original link.",
                status_code=403,
                headers=HEADERS,
            )
        return RedirectResponse("/collect/", status_code=303, headers=HEADERS)

    @app.post("/{action}")
    async def exchange(action: str, request: Request) -> Response:
        """Validate a fragment in a bounded same-origin POST and require explicit claim.

        Args:
            action: Preview or claim operation.
            request: Recipient request without operator authentication.
        Returns:
            Identity redirect instructions, approved details, a one-time key or generic denial.
        """
        if (
            action not in ("preview", "claim")
            or request.headers.get("origin") != origin
            or request.headers.get("content-type") != "application/json"
            or not endpoint
        ):
            return Response(status_code=403, headers=HEADERS)
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 4 or int(size) > 1024:
            return Response(status_code=413, headers=HEADERS)
        now = time.monotonic()
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 120:
            return Response(status_code=429, headers=HEADERS)
        attempts.append(now)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError
            fragment = body.get("token")
            claim = body.get("collection") if action == "claim" else None
            if action == "claim" and (not isinstance(claim, str) or not claim):
                raise ValueError
            actor = None
            if provider and not fragment:
                if request.session.get("until", 0) <= time.time():
                    raise ValueError
                verifier = request.session["verifier"]
                actor = request.session["actor"]
            else:
                if not isinstance(fragment, str) or not re.fullmatch(
                    r"[a-zA-Z0-9_-]{43}", fragment
                ):
                    raise ValueError
                verifier = digest(fragment)
                if provider:
                    if claim:
                        raise ValueError
                    request.session.clear()
                    request.session["pending"] = verifier
                    params = (
                        {"acr_values": provider.required_acr}
                        if provider.required_acr
                        else {}
                    )
                    redirect = await client.authorize_redirect(
                        request, origin + "/collect/callback", **params
                    )
                    return JSONResponse(
                        {"login": redirect.headers["location"]}, headers=HEADERS
                    )
            result = await run_in_threadpool(
                collect, root / ".gateway/keys", verifier, actor, claim
            )
            if provider and claim:
                request.session.clear()
            return JSONResponse({**result, "endpoint": endpoint}, headers=HEADERS)
        except (ValueError, KeyError):
            return Response(status_code=404, headers=HEADERS)
        except (sqlite3.Error, OSError):
            return Response(status_code=503, headers=HEADERS)
