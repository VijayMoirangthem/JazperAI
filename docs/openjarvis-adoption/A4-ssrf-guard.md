# A4. SSRF guard for URL-fetching code

**Effort:** S. **Depends on:** nothing.

## Goal
Any code that fetches a URL chosen by a user, a model or a web page must refuse private/internal targets (the PC's own services, the router, cloud metadata addresses) so an injected instruction cannot make Jazper read your local network.

## Evidence
* Our fetchers with variable URLs (audit 2026-12-12): `agents/roster/phantom_agent.py:40` (`requests.get(url)`), `core/services/knowledge_service.py:77` (`requests.get(url)`), `core/files/service.py:132` (has `follow_redirects=False`, but no address check). Fixed-endpoint calls (Groq, Google, embeddings provider) are not affected.
* Our only existing guard is `core/remote_guard.py` (protects the *server* from remote callers), not the *client* side.
* Theirs: `security/ssrf.py`: resolves the hostname, rejects loopback/private/link-local/metadata addresses, validates redirects.

## Design
`core/ssrf.py`:
* `check_url(url) -> None | raises SSRFError`: scheme must be http/https; no credentials in the URL; resolve **all** A/AAAA records and reject if any is loopback, private (10/8, 172.16/12, 192.168/16), link-local (169.254/16, fe80::/10), unique-local (fc00::/7), CGNAT/Tailscale (100.64/10), multicast, or the unspecified address; hostnames like `localhost` and `*.local`/`*.internal` rejected before resolving; IP literals in decimal/hex/octal forms normalised first.
* `safe_get(url, ...)`: performs the check, **pins the resolved IP** for the connection (defeats DNS rebinding), follows redirects manually (max 3) re-checking each hop, caps response size and time.
* Allowlist override `ssrf.allow_hosts` (empty by default) for a deliberate local integration; every use is logged.
* Apply to `phantom_agent`, `knowledge_service` and `files/service` (replace the raw calls).

## Failure modes
DNS failure -> blocked (fail closed) with a clear error. Legit internal fetch needed -> add the host to the allowlist knowingly.

## Tests
Blocked: loopback, `localhost`, private ranges, link-local metadata (169.254.169.254), IPv6 loopback/ULA, decimal/hex IP forms, `0.0.0.0`, credentials in URL, `file://`, `gopher://`, redirect to a private address, hostname resolving to a mix of public and private. Allowed: a public address (resolver faked). Size/time caps. DNS-rebinding pin (second resolution returning a private IP is not used).

## Acceptance
All three call sites use the guard; the adversarial list above is blocked in tests; existing tests for those modules still pass.
