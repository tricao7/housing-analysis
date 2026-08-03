# Operations guide

## Local containers

1. Copy `.env.example` to `.env` and replace `SECRET_KEY` with a random value of at least 32
   characters.
2. Start the full local stack:

   ```bash
   docker compose up --build
   ```

3. Open <http://localhost:8080>. The container runs migrations before starting Gunicorn. Data in
   PostgreSQL and `instance/` is stored in named Docker volumes.

The compose file deliberately sets `ALLOW_INSECURE_COOKIES=true` because it is a local HTTP
example. Never set that variable in a real deployment; terminate TLS at the application or trusted
reverse proxy and set `ENABLE_HSTS=true` only after HTTPS is verified end to end.

## Health checks

- `GET /healthz` reports that the web process is running and has no dependency check.
- `GET /readyz` performs a lightweight database query and returns `503` if PostgreSQL is not
  reachable. Use this endpoint for readiness/load-balancer checks.
- Every response includes a generated `X-Request-ID`. Ask a user for this value when investigating
  a support report and include it in operator-side logs/diagnostics; it is generated server-side
  and does not encode account, client, listing, or query-string data.
- Session cookies are HTTP-only and SameSite=Lax. On registration, password login, OAuth
  completion, and sign-out, the app clears any prior session state before establishing or ending
  the workspace identity. Keep TLS and secure cookies enabled in every non-local deployment.

## First-run diagnostics

Run the read-only setup check after configuring `.env` and before starting a refresh worker:

```bash
flask doctor
```

It verifies database reachability, the Alembic revision, session-secret posture, local source
directories, model artifact availability, and optional integration completeness. It never prints
credentials or calls external APIs. Use `flask doctor --strict` for a production-readiness gate
(warnings also make strict mode fail), or `flask doctor --json` for automation.

## Synthetic workflow smoke test

Contributors can exercise the release-critical private agent workflow without real listings,
client data, or external APIs:

```bash
python -m pytest -q tests/test_agent_workflow_smoke.py
```

The test creates an isolated synthetic workspace, signs in, checks client/listing/rent-evidence/
decision/review/report pages, and verifies the private JSON export. It is also part of the normal
full test suite run by CI.

## Browser dependency policy

The only third-party browser script is the Chart.js release referenced in `base.html`. It is
version-pinned, protected with subresource integrity, and explicitly allowed by the Content
Security Policy only for `https://cdn.jsdelivr.net`. If a deployment requires no external CDN
traffic, vendor the exact verified asset locally and remove that origin from the CSP in the same
change.

## Refresh operations

Use `flask refresh-market-data` for an auditable one-off refresh. Each source reports separately,
so one unavailable API or file does not conceal successful updates. Run the refresh scheduler under
a process supervisor for recurring ingestion. Before enabling new feeds, confirm their license,
preserve raw-download provenance, and verify their coverage in the Data Coverage view.

## Backups and restore rehearsal

Back up PostgreSQL before schema upgrades and rehearse restoration periodically:

```bash
pg_dump --format=custom --file=housing_analysis.dump housing_analysis
createdb housing_analysis_restore
pg_restore --dbname=housing_analysis_restore housing_analysis.dump
```

Back up the model artifact in `instance/models/` separately. A backup is not operationally useful
until it has been restored successfully into a clean database.

## Release and schema safety

Every pull request runs the test/lint/compile checks plus PostgreSQL migration upgrade → downgrade
to base → upgrade again. Treat a migration as incomplete until that round trip is green in CI.
For a deployed environment, take and restore-test a backup before applying a migration; do not use
the CI rollback sequence against a live database.
