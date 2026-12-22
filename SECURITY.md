# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| `0.1.x` | Yes |

## Security Model

- SkyGate is an **in-process, deterministic safety and concurrency control plane** that never invokes OS mouse/keyboard input directly—it validates and gates action proposals before a driver executes them.
- All SVG guidance overlays escape untrusted UI labels via `html.escape` to prevent SVG/XSS injection when rendered in desktop HUD WebViews.
- Sensitive text inputs can be flagged with `via_stdin=True` (following the `vercel-labs/agent-desktop` `--stdin` pattern) so drivers avoid leaking credentials into process argv logs.

## Reporting a Vulnerability

Please do **not** report security issues in public GitHub issues. Report privately via GitHub Security Advisories (`https://github.com/ginio15/skygate/security/advisories/new`) or email `giorgos.iniotakis@gmail.com`.
