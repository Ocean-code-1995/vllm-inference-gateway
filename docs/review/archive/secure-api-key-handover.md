# Secure API key handover

Accepted locally on 2026-12-13 after the operator walkthrough. See the [access handbook](../../handbook/operations/access.md#one-time-collection) and [remaining site checks](../../todos/customer-deployment.md).

## Verification for review

- 70 Python tests passed, including upgrade of an older store, simultaneous claims, role checks, expiry, cancellation, account changes and recovery. The OIDC test used signed fixture identities on a separate recipient host with a simulated provider.
- The production frontend build and 10 Chromium tests passed. A separate disposable HTTPS run issued a link through the administrator UI and collected it at a 375-pixel viewport in an independent browser context. Replay failed and the console showed the issued key. The fixture suite also exercised timed clearing.
- `make verify-apple` passed against the already running Apple M4 engine with vLLM Metal 0.34.0 and vLLM 0.34.0+cpu. The saved profile identifies `mlx-community/Qwen3-0.6B-4bit` revision `73e3e38d981303bc594367cd910ea6eb48349da8`. Three sequential text streams requested OK with thinking disabled and a 16-token output limit. A collected key, its replacement and a post-restore key generated successfully. Restore rejected prior keys and a pending link.

Open site checks include the real provider, TLS proxy and recipient network policy. See the [customer deployment checklist](../../todos/customer-deployment.md). The [onboarding guide](../../how-to/onboard-a-consumer.md) covers the accepted workflow.
