# Security Policy

## Supported version

Security fixes are applied to the latest `main` branch while the project is pre-1.0.

## Reporting a vulnerability

Please do not open a public issue for a suspected vulnerability or exposed secret. Use GitHub’s
private advisory flow at:

<https://github.com/tricao7/housing-analysis/security/advisories/new>

Include a concise reproduction, affected path/version, expected impact, and any mitigation you
have identified. We will acknowledge reports promptly, investigate privately, and coordinate a
fix before disclosure where practical.

## Security boundaries

The application treats account data, saved areas, notes, listings, lender scenarios, and generated
briefs as private user data. It must not store owner/contact enrichment or borrower-level HMDA
data. Production deployments require a unique `SECRET_KEY`, HTTPS, and secure session cookies.
