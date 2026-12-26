# Security checklist

Reviewed 26 Dec 2026 (finishing plan Day 7, done early). No high findings open.

## Headers and cookies
- Strict same-origin Content-Security-Policy (no inline script/style, no
  external resources; map picker iframe is same-origin), Permissions-Policy
  (geolocation only for the map, camera/microphone/payment off),
  Cross-Origin-Opener/Resource-Policy same-origin, nosniff,
  Referrer-Policy same-origin, X-Frame-Options SAMEORIGIN.
- Production: HTTPS redirect, secure session/CSRF cookies, HSTS one year
  with subdomains (no preload until the final domain is settled).
- Session cookie HttpOnly + SameSite=Lax, 12-hour age. Passwords need
  10+ characters and pass common/numeric/similarity validators.

## Rate limits (database-backed, shared across workers)
Identities are HMAC-hashed; no emails, IPs or user ids are stored.
- Auth: register/reset 3 per email, login 5 per email / 20 per IP,
  verify/confirm 10 per IP (all per 10 minutes).
- Report submission: 10 per account, 30 per IP. Ticket actions: 60 per
  account. Public map search/lookup: 60 per IP, nearby: 120 per IP.
- AI suggestions 30-60, analytics 30-60 per IP.
- Behind Render, set `CIVIC_TRUST_PROXY=1` so the real client IP and
  scheme come from the proxy's forwarded headers; never enable it when
  clients can reach the app directly (headers would be spoofable).

## Uploads
Photos: max 3, 5 MiB and 16 megapixels each, JPEG/PNG/WebP only, decoded
and re-encoded to JPEG (EXIF/metadata stripped), stored privately with
0600 permissions and served only through authorised, no-store responses.
Request ceilings: 16 MiB body, 1 MiB non-file data, 50 fields, 4 files.

## Privacy review (every endpoint)
- Citizens see only their own reports/photos/notifications; officers only
  their department; workers only active assignments; analytics scoped the
  same way. Public nearby results are grouped counts with coordinates
  rounded to ~100 m and only for reports marked public.
- Register/reset always return 202 and login errors are generic, so
  accounts cannot be enumerated. Email notifications carry only ticket
  number, status and the public note. Request logs record route names,
  never URLs, query strings or bodies. Secrets come from the environment;
  production refuses short/default secret keys and wildcard hosts.

## Dependency audit
`pip-audit` (now in requirements-dev.txt; run it in CI on Day 9) on
26 Dec 2026: one finding, Pillow 13.0.0 CVE-2026-137940 (ImageMath
divide/modulo crash via crafted TIFF). Not exploitable here: uploads are
restricted to JPEG/PNG/WebP and ImageMath is never used. No fixed Pillow
release exists yet; upgrade when one ships. All other pinned packages
(Django, DRF, psycopg, django-leaflet, python-dotenv, pytest, ruff) clean.
