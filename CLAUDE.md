# Housing Intelligence Workspace — Claude guidance

## Project purpose

Housing Intelligence Workspace is a server-rendered Flask application for agents and investors
evaluating residential real-estate markets and property options. It combines public market data,
private workspace evidence, and transparent calculations to:

- browse market indicators by geography;
- train and display a 12-month home-appreciation investment score; and
- track candidate listings, rental comparables, decision records, and lender loan scenarios.

This is a decision-support tool, not financial advice. Keep model output and mortgage calculations clearly framed as estimates.

## Stack and entry points

- Python 3 with Flask, Flask-SQLAlchemy, Flask-Migrate, Flask-WTF, PostgreSQL, pandas, and scikit-learn.
- Application factory: `app.create_app()` in `app/__init__.py`.
- Local entry point: `python app.py` (defaults to port 8080).
- Configuration: `config.py`, populated from `.env`; use `.env.example` as the safe template.
- Dependencies: `requirements.txt`.
- Migrations: `migrations/` (Alembic / Flask-Migrate).

## Repository layout

- `app/blueprints/`: feature-owned Flask routes and WTForms definitions.
  - `dashboard`: landing-page summary.
  - `markets`: raw regions and market-factor time series.
  - `listings`: manually entered candidate homes.
  - `scenarios`: lender quotes for one listing and derived comparison figures.
  - `investment`: persisted ML investment scores.
  - `workspace`: authenticated saved areas, buy boxes, reviews, account controls, and export.
  - `auth`: email/password and Google OAuth flows.
  - `intelligence`: public-source data coverage and county-property research.
- `app/models/`: SQLAlchemy models. Import each new model from `app/models/__init__.py` so Alembic discovers it.
- `app/services/data_sources/`: Zillow, FRED, Census, and public professional-source
  retrieval/ingestion code. Keep provider-specific behavior here.
- `app/services/rent_comps.py`: pure comparable-selection logic. It requires three recent,
  like-for-like comps before returning a suggested rent.
- `app/services/mortgage.py`: framework-free mortgage math. Keep it pure and independently testable.
- `app/services/scoring.py`: loads the trained model and persists scores; do not run model inference during web requests.
- `app/ml/`: feature construction, train/evaluation flow, and model-artifact loading.
- `app/templates/` and `app/static/`: Jinja templates and frontend assets.
- `data/`, `instance/`, `.env`, `.claude/`, and `claude_history/` are local/ignored runtime inputs or artifacts; do not add their contents to Git.

## Local setup and common commands

```bash
pip install -r requirements.txt
cp .env.example .env
createdb housing_analysis
flask db upgrade
flask doctor
python app.py
```

Data loading has a required dependency order:

```bash
flask ingest-zillow
flask ingest-fred
flask ingest-census --year 2022
flask train-model
flask score-regions
```

- Zillow ingestion establishes `Region` records and must happen first.
- FRED requires `FRED_API_KEY`; Census requires `CENSUS_API_KEY`.
- Training saves a model only when it beats the naive baseline.
- Re-score regions after new market data; retraining is separate.
- To inspect available CLI commands: `flask --help`.
- `flask doctor` is read-only and must never output credentials, database URLs, client records,
  or user-provided data. It may identify configuration gaps by integration name only.

Run the committed checks before handing off behavior changes:

```bash
python -m pytest -q
python -m ruff check app tests config.py wsgi.py
python -m compileall -q app wsgi.py
```

Add focused pytest coverage for behavior changes, especially pure calculation and authorization
logic. Use the `testing` config (`FLASK_ENV=testing`) for database-backed unit tests; it uses an
in-memory SQLite database with CSRF disabled.

## Data and ML invariants

- `MarketFactor` is the shared long-form time-series table. Its uniqueness is `(region_id, source, series_code, as_of_date)`; preserve idempotent ingestion/upserts.
- `Region` geography fields are intentional: county FIPS is the reliable Census join key; state mappings are backfilled from the static reference table; metros do not have a parent-region relationship.
- The feature pipeline must be leak-free: features at date `T` may use only data available at or before `T`; the label is appreciation from `T` to `T + 12 months`.
- Preserve the ACS publication lag in `app/ml/features.py` when changing Census features.
- Evaluation is chronological by date, never a random row split.
- Persist model version and score explanation with every `InvestmentScore`. Do not make investment scores a live request-time calculation.
- The current score explanation is global feature importance, not per-region attribution. Do not describe it as a personalized causal explanation unless the implementation changes.

## Application conventions

- Follow the existing factory/extension pattern. Import `db`, `migrate`, and `csrf` from `app.extensions`, not by creating new extension instances.
- Keep routes thin: query/orchestrate in blueprints, put reusable domain logic in services, and keep external API work in data-source modules.
- Use SQLAlchemy 2-style `db.select(...)` / `db.session.execute(...)` as in the existing code.
- Form mutations should validate with `validate_on_submit()`, commit explicitly, and redirect after successful POSTs.
- Preserve CSRF protection on mutating browser routes.
- Keep all customer-created records private by owner. New listing-adjacent records must verify
  both the listing and record owner before they can be read or mutated.
- Rental comps are manually entered, dated evidence. Do not scrape portals or add owner, tenant,
  phone, email, or contact-enrichment fields. Do not apply an estimate without the explicit
  evidence threshold in `rent_comps.py`.
- An observed rental-comp rent is source evidence. Never overwrite it with a judgment call;
  keep any manual adjustment separate, bounded, and explained, and preserve both values in the
  decision snapshot and report.
- Rental-comp CSV imports are private, atomic, and fingerprinted per listing. Preserve the
  validation-before-write behavior in `rent_comp_import.py`; never partially import a malformed
  file or treat an unknown source URL as safe.
- Rental-comp evidence quality is a deterministic auditability signal, not a rent forecast. Keep
  its published factors (count, recency, traceable links, source diversity, and adjustment
  reliance) reproducible, separately versioned, and persisted in immutable decision snapshots.
- Each saved rental comp must expose the exact matching or exclusion rule used at the time of an
  estimate. Preserve that eligibility audit in immutable decision and comparison snapshots; do
  not quietly turn non-qualifying context comps into supported-rent evidence.
- A user-owned rental-comp policy may tune matching standards only within the published safe form
  bounds. Keep the no-fewer-than-three matching-comp floor, calculate with the policy explicitly,
  and snapshot both the policy and each comp's eligibility result before a decision is saved.
- Property diligence checklist tasks are a private, idempotent convenience layer over action
  items—not a new CRM or a reason to duplicate history. Never recreate completed/canceled steps,
  and keep every generated task scoped to the listing's owner and optional client matter.
- The listing report is intentionally authenticated and browser-printable, not a public sharing
  URL. Keep its evidence and limitations aligned with the current listing data; immutable
  historical handoffs belong in a `ListingDecision` snapshot. The immutable decision-report route
  may read only the saved snapshot, never the mutable listing, comp, buy-box, or lender records.
- Listing outcomes are later, private property facts. Pair sale price with sale date and achieved
  rent with its observation date; compare rent only with a recorded immutable decision baseline.
  Do not add tenant, owner, contact, or enrichment fields to outcome capture.
- Public parcel facts may be shared source-cache data, but lookup history is private workflow
  context. Do not render globally recent property/address/APN searches or expose one user's
  research trail to another user.
- Client matters are privacy-minimized organization records, not a CRM. Do not add client phone,
  email, contact enrichment, owner, or tenant fields without an explicit privacy/security design;
  deleting a matter must preserve its linked listing research by clearing the association.
- Action items are user-owned, due-dated workflow records. Keep all mutation paths CSRF-protected
  and owner-scoped; deleting a client matter or listing must retain the action history while
  clearing only its optional context association. Calendar export must be owner-scoped, use
  escaped/folded iCalendar text, and send `Cache-Control: no-store, private`.
- The dashboard’s command-center metrics and upcoming actions must be scoped to `current_user`;
  never use global counts or show another workspace’s client, listing, or action-item data.
- Listing search and client/decision filters must remain owner-scoped. Treat `no_decision` as a
  distinct filter token; it is not interchangeable with the intentional `researching` decision
  status.
- Candidate comparisons are private to the selected listings' owner and are limited to two to
  five records. A comparison must apply a selected buy box consistently to every candidate and
  withhold its derived metrics for missing inputs rather than comparing fabricated values.
- Saved listing comparisons are immutable private snapshots. Their detail/report routes may read
  only the saved record, never current listing, comp, outcome, decision, or buy-box data; deletion
  is the only allowed mutation after capture.
- The property pipeline is a private operating view built from the latest immutable decision and
  next open action. Keep absence of a decision distinct from an explicit `researching` decision;
  it is a workflow signal, not a stage to infer away.
- Preserve the shared accessibility contract: meaningful landmarks, a skip link to
  `#main-content`, visible `:focus-visible` treatment, associated field errors, and feedback that
  stays available until a user dismisses it. Do not introduce timed disappearance for messages.
- Chart.js is an integrity-pinned external script. If changing its version or source, update the
  SRI hash and the narrow CSP allowlist together; do not weaken `script-src` broadly to make charts
  render.
- Keep `X-Request-ID` generated server-side for every response. Do not reflect caller-supplied
  IDs or derive correlation values from account/client/listing data.
- `flask create-demo-workspace` must remain explicit, synthetic-only, and no-overwrite. It is a
  local onboarding aid, never a source of market facts, recommendations, or real property data.
- For templates, pass prepared data rather than issuing queries from Jinja.
- Keep derived loan figures out of the database. `LoanScenario` stores lender terms; `mortgage.py` computes payment, interest, PMI, cash to close, and effective APR on demand.
- Treat money inputs carefully: model fields use `Numeric` where appropriate, while the calculator accepts floats. Validate nonnegative prices, payments, fees, and plausible rates/terms.

## Database changes

When changing SQLAlchemy models:

1. Update the relevant model and `app/models/__init__.py` if it is new.
2. Create a migration with `flask db migrate -m "describe change"`.
3. Review the generated migration rather than assuming autogeneration captured enum, constraint, index, or data-migration intent correctly.
4. Apply and validate with `flask db upgrade` against a disposable/local database.

Do not edit an already-applied migration to change a deployed schema. Add a follow-up migration instead.

## Working safely

- Never print, commit, or overwrite `.env`; it may contain API keys and database credentials.
- Do not commit generated model artifacts, downloaded Zillow files, or other ignored runtime data.
- Check `git status` before editing. This repository may contain user work in progress; preserve unrelated modifications.
- Avoid destructive database commands. Ask before dropping/recreating a database or running broad data-deletion operations.
- Update `README.md` when setup, required environment variables, CLI workflows, or user-visible capabilities change.
