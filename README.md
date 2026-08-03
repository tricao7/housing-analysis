# Housing Intelligence Workspace

A private Flask workspace for real-estate agents and investors to compare housing-market evidence,
research a property, document a decision, and underwrite a rental case. It is decision support,
not an appraisal, financial advice, or a promise of outperformance.

## Workspace MVP

The app now provides a private, authenticated area-selection workspace. Sign up with email/password (and optionally Google OAuth), compare source-backed metro/ZIP scorecards, save private research notes, and generate an on-demand AI brief from the displayed dated evidence only.

Add these optional values to `.env` to enable integrations:

```bash
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
HUD_API_TOKEN=
```

Zillow ZHVI files live in `data/zillow_zhvi/`; metro pages drill into ZIPs after ingestion. To add current rental-price trends, place official Zillow ZORI CSV exports in `data/zillow_zori/` and rerun `flask ingest-zillow`. Without ZORI, the workspace explicitly uses the Census median-rent proxy and reduces confidence. Recommendations are decision support, not investment, legal, or lending advice.

## What it does

- **Markets** — browse home-value trends (Zillow ZHVI) and economic indicators (FRED, Census ACS) by state, metro, or county.
- **Investment Scores** — a scikit-learn model predicts each region's likely 12-month home-price appreciation and surfaces it as a 0–100 score with a Good/Neutral/Caution label.
- **Listings & Scenarios** — save specific homes you're considering and compare lenders' quotes (rate, points, fees) side by side, with a national average rate for context.
- **Buy Boxes** — define private acquisition criteria and conservative financing assumptions, then
  evaluate each listing’s location, attributes, price, and projected rental cash flow without
  treating missing operating inputs as zero.
- **Rental Underwriting** — calculate preliminary NOI, cap rate, DSCR, annual cash flow, and
  cash-on-cash return from entered operating assumptions; the app withholds these metrics when
  required costs are unknown and labels unmodeled costs explicitly.
- **Rental Comparables** — keep private, dated, source-backed rental comp evidence for a listing.
  The app proposes a rent only when at least three recent like-for-like comps support the median;
  it never scrapes listing portals, stores owner/tenant/contact information, or turns weak comp
  coverage into an optimistic underwriting assumption. Observed rent stays separate from an
  optional, explained agent adjustment, so raw and adjusted evidence remain reviewable in the
  workspace and a saved decision record. A separate, published evidence-quality score evaluates
  comp count, recency, source-link coverage, source diversity, and adjustment reliance—it does
  not claim to predict rent accuracy. Agents can also import vetted MLS/broker CSV exports
  atomically; the same rows are safely skipped on a repeat import.

  Each agent can set a private, bounded matching policy for their workspace—minimum comp count,
  observation age, square-footage and bathroom tolerance, and property-type/bedroom equivalence.
  The defaults remain conservative, and the app will not permit fewer than three matching comps.
  Every property decision and saved comparison captures the exact policy and per-comp inclusion or
  exclusion reason used at the time, so later settings changes cannot rewrite historical evidence.

  Start from [the rental-comp CSV template](docs/rental_comps_template.csv), or download the
  parser-aligned template directly from an owned listing’s import page. Imports accept only
  property/rent evidence and source metadata—never owner, tenant, or contact data.
- **Downside Stress Tests** — compare base, downside, and severe rent/vacancy/expense/rate cases
  before a property decision; the exact scenario outputs are retained with decision records.
- **Decision Records** — keep an immutable property-decision timeline that captures the chosen
  buy-box result, operating assumptions, and lender terms at the time of each decision. Each
  record can produce its own print-safe report that never changes when live research is edited.
- **Outcome Review** — record verified sale and achieved-rent facts after a property resolves,
  then compare them against list price and the most recent immutable decision estimate. The app
  retains dates, withholds variances when no decision baseline exists, and never stores tenant or
  contact data.
- **Client-ready Reports** — produce a private, browser-printable property decision report with
  the visible comp evidence, underwriting screen, decision rationale, and clear limitations.
  It remains authenticated; agents can print or save it as a PDF without making their workspace
  public.
- **Client Matters** — organize listings and decision history around private client/matter labels
  and stages. This is intentionally not a contact-enrichment CRM: no phone, email, owner, tenant,
  or scraped contact data is collected.
- **Action Items** — track dated private follow-ups against a client matter or listing, surface
  overdue work in the review queue, and retain completed/canceled task history without requiring
  a third-party task service. Export open items as a private all-day `.ics` calendar file for
  a local calendar workflow—no external account connection is needed. Filter the private action
  queue by status, priority, due window, client matter, or property as a pipeline grows. Each
  property can also create a repeatable, idempotent diligence checklist for rent evidence,
  operating costs, records/disclosures, financing, and the decision record; it never recreates
  completed or canceled work.
- **Agent Command Center** — start from active client matters, listings, open/overdue actions,
  and the next follow-ups before drilling into market-selection data.
- **Scalable Property Pipeline** — search private listings by address, city, ZIP, or property type
  and filter by client matter or current decision state, including a distinct “no decision
  recorded” view for documentation gaps. Select two to five candidates for a side-by-side private
  comparison; one optional buy box is applied consistently to every property, while missing rent
  or operating inputs remain withheld. The default pipeline board groups each listing by its
  latest documented decision and makes the next private action visible without inferring a stage.
  Save a named comparison to preserve its selected properties, raw/adjusted comp evidence,
  outcomes, and shared assumptions as an immutable private shortlist record.
- **Accessible by default** — shared pages include keyboard skip navigation, visible focus states,
  screen-reader error/feedback semantics, and reduced-motion support.
- **Review Queue** — prioritize stale market research, listings without a current decision, and
  unavailable or stale data sources before the next investment decision.
- **Private Data Export** — download a portable JSON copy of your workspace without exposing
  passwords, OAuth identifiers, or records owned by other users.
- **Account Privacy** — permanently delete a confirmed workspace after export; shared public
  market data remains available to other users while private records are removed.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # then fill in SECRET_KEY, FRED_API_KEY, CENSUS_API_KEY

createdb housing_analysis
flask db upgrade
flask doctor
```

`FRED_API_KEY` and `CENSUS_API_KEY` are free — sign up at the URLs in `.env.example`.
`flask doctor` is a read-only local setup check: it reports database/migration status, data-folder
readiness, model availability, and optional integrations without printing any secrets. Add
`--strict` for CI or a production-readiness gate, or `--json` for a machine-readable result.

To explore the private agent workflow without downloading data or using a third-party account,
create a clearly synthetic workspace and then sign in at <http://localhost:8080>:

```bash
flask create-demo-workspace --email demo@example.com --password 'choose-a-strong-local-password'
```

The command refuses to overwrite an account and creates only synthetic client, listing, rent-comp,
buy-box, decision, and action-item records. Delete the demo workspace from **Settings** when done.

For a reproducible local PostgreSQL stack, copy `.env.example`, set a random `SECRET_KEY`, and run:

```bash
docker compose up --build
```

See [the operations guide](docs/OPERATIONS.md) for health checks, HTTPS guidance, refreshes, and
backup/restore rehearsal. The CI workflow verifies linting, unit tests, compilation, and applied
PostgreSQL migrations on every pull request. Maintainers should follow the documented
[release process](docs/RELEASING.md) and [changelog](CHANGELOG.md) before publishing a tag.

## Professional public-data layers

The workspace supports official public extracts for Census Building Permits, BLS LAUS, FHFA HPI,
HUD Fair Market Rents, CFPB/FFIEC HMDA aggregates, and FEMA National Risk Index. Place normalized
official CSV extracts in `data/public/<source>/` and run:

```bash
flask ingest-professional-data
```

See [the input schema](data/public/README.md). Source availability, cadence, latest observation,
and any missing-file warning are visible under **Data** in the app. The normal refresh worker also
checks these sources and preserves successful source results even if another source is unavailable.

**California property research:** San Diego and Los Angeles use official public GIS lookup only and
retain APN/address/land-use/zoning fields that are publicly exposed. The app does not scrape portals
or store owner/contact enrichment, and it does not expose a shared history of another workspace's
property lookups. Orange County remains availability-only until a permitted source is supplied.

## Loading data

Run in order:

```bash
flask ingest-zillow            # loads the local CSVs in data/zillow_zhvi/ — no API key needed
flask ingest-fred               # national + state indicators — requires FRED_API_KEY
flask ingest-census --year 2022 # ACS 5-year demographics — requires CENSUS_API_KEY
flask train-model                # trains the investment-score model; only saves if it beats a naive baseline
flask score-regions              # scores every region with the current trained model
flask backtest-appreciation      # persists three embargoed, historical walk-forward evaluations
```

Re-run `flask ingest-zillow` whenever Zillow's CSVs are refreshed, and `flask score-regions` monthly as new data lands — it doesn't require retraining.

## Keeping public data current

Run one refresh at any time with:

```bash
flask refresh-market-data
```

To rebuild only the transparent market scorecards after a local data import:

```bash
flask refresh-area-snapshots
```

For periodic polling, keep the dedicated worker running under a process supervisor (for
example macOS `launchd`):

```bash
flask run-refresh-scheduler --interval-hours 24
```

Each run records its outcome and source coverage in the Workspace UI. FRED/Census are skipped
and reported clearly when their API keys are unavailable; Zillow refreshes only the local files
in `data/zillow_zhvi/` and `data/zillow_zori/`. Scheduled Zillow jobs re-upsert the most recent
36 months by default; the manual `flask ingest-zillow` command remains a full-history import.

The predictive model is a tree ensemble trained on country, state, metro, and county history so
it can run comfortably on a local machine. It uses Zillow price history plus dated FRED mortgage,
employment, inflation and policy-rate context and Census population, income and rent signals.
ZIP forecasts use the same trained model with that ZIP's own Zillow history and its available
state/national public context, rather than forcing millions of ZIP observations through the
training matrix.

## Forecasting and historical verification

The **Backtests** page runs three historical walk-forward evaluations. For a forecast made at a
historical date, the trainer is restricted to observations at least 12 months older, because a
12-month appreciation label was not known yet at the forecast date. The page stores each dated
prediction, Zillow's later observed ZIP/region outcome, mean absolute error, directional accuracy,
and a transparent trailing-trend baseline.

The application only saves a newly trained model when its embargoed chronological holdout beats
that baseline. If it does not, the existing artifact stays unchanged and the backtest makes the
shortfall visible instead of claiming an edge.

For a specific home, add the original list date and ZIP under **Underwrite**, then select **Backtest
historical ZIP**. It fits a separate tree model using only observations known before that listing
date and compares its prediction with Zillow's later ZIP outcome. This estimates public market
movement for that ZIP, not an appraisal of the individual property. Add the actual sale price and
date later to retain the property's realized outcome alongside the Zillow ZIP outcome. Forecasts
are decision-support analysis, not a guarantee of appreciation or financial advice.

If this is an existing local database, sign up first and then transfer pre-authentication
listings and lenders into that workspace:

```bash
flask claim-legacy-data --email you@example.com
```

## Quality checks

```bash
python -m pytest -q
python -m ruff check app tests config.py
```

## Running the app

Getting the PostgreSQL database to run first.

```bash
brew services restart postgresql@14 # restart
brew services stop postgresql@14 # stop
brew services start postgresql@14 # start

psql postgres # running the postgres with bash
  - \l # List all databases
  - \c # change to a separate db
  - \dt # list all tables in database
```

Running the Application

```bash
python app.py
```

Visit http://localhost:8080.

## Branding

Drop your logo/favicon files into `app/static/img/brand/` (see the README there for exact filenames) — the templates pick them up automatically.

## Open-source project

The project includes [contribution guidance](CONTRIBUTING.md), a [code of conduct](CODE_OF_CONDUCT.md),
a [security policy](SECURITY.md), GitHub issue/PR templates, and a [product roadmap](docs/ROADMAP.md).
It is licensed under [Apache-2.0](LICENSE), which permits use, modification, and redistribution
while preserving license and notice requirements. Data sources remain subject to their own terms;
the application license does not grant rights to third-party data.

## Architecture

See `app/` for the application package (models, blueprints, services, ML pipeline). Each blueprint (`dashboard`, `markets`, `listings`, `scenarios`, `investment`) owns its own routes and templates. `app/services/data_sources/` holds the Zillow/FRED/Census ingestion code; `app/services/mortgage.py` holds the loan-comparison math; `app/ml/` holds the feature engineering, training, and scoring pipeline.
