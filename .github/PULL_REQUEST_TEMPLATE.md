## Summary

Describe the user-facing outcome and why it belongs in the project.

## Evidence and safety

- [ ] Private workspace ownership/authorization was preserved.
- [ ] No secrets, owner/contact enrichment, or borrower-level data was added.
- [ ] New public data has authoritative URL, license/terms, dates, cadence, and provenance.
- [ ] Model-related changes preserve publication lags and chronological validation.

## Verification

- [ ] `python -m pytest -q`
- [ ] `python -m ruff check app tests config.py wsgi.py`
- [ ] `python -m compileall -q app wsgi.py`
- [ ] Migration reviewed and tested on PostgreSQL, if schema changed.

## Screenshots or notes

Use synthetic data only.
