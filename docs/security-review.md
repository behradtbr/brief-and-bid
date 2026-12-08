# Security and reliability review

Scope: private, loopback-only, single-workspace MVP. Automated tests are in `tests/test_system.py`; executed results and dependency audit are in `docs/evidence/`. No independent penetration test or production security certification is claimed.

Implemented controls:
- Access-key login with constant-time byte comparison, bounded login attempts per local address, signed 12-hour session cookie, HttpOnly and SameSite Strict. Optional Secure cookie for TLS deployments.
- Raw Host allowlist before URL reconstruction and raw ASGI path for authentication decisions. Host-confusion regression cases cover path/query/authority manipulation. TrustedHost middleware adds a second check.
- Origin validation for write requests, JSON-only submissions, 64 KiB streamed request bound even without Content-Length, Pydantic lengths/enums and schema rejection.
- Private data directory, generated access-key mode 0600, parameterized SQL, foreign keys, WAL, version records, immutable source briefs and compare-and-set outcome transitions.
- No arbitrary URL fetch, scraper, model tool execution, external submission, upload parser or shell execution from client content. Client content is treated as untrusted data in prompts.
- Static DOM rendering uses textContent for user/model fields. CSP restricts script/connect/style sources; frame embedding is denied. No third-party scripts, analytics or fonts.
- Configurable inference timeout, stream identity/size/completion checks, one transient retry for busy/unavailable service, one targeted quality repair, explicit concurrency admission and cancellation. Failed/partial outputs are not persisted.
- No prompt content in server logs. Trace IDs, latency and token counters accompany saved drafts; raw client data stays in the private local SQLite file. Evaluation evidence contains only synthetic jobs.

The initial audit found advisories in old Starlette, pytest and pip. FastAPI/Starlette and pytest were patched, and pip upgraded in the isolated environment. The final pip-audit run reports no known vulnerabilities in that environment; this is a time-bound advisory scan, not proof of absence of flaws. Before/after JSON evidence is retained. Re-run on dependency updates.

Residual risks: local OS users with account privileges can read data; no at-rest encryption or automatic retention/deletion; single workspace has no per-user isolation; stateless sessions cannot be individually revoked (rotate the key to revoke all); local model endpoint trusts local callers; no WAF, distributed rate limiting or external TLS provisioning; one-worker admission control is not cross-process; request-body intake relies on server/proxy read timeouts against slow clients. Do not expose this installation directly to the internet.

Prompt injection defenses reduce risk but do not prove immunity. The model can still infer unsupported facts or make persuasive overclaims outside targeted patterns. User review is required before sending. No model-judge score substitutes for factual checking.
