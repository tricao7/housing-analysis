# Housing Market Monitor

A Flask app for tracking housing-market fundamentals, scoring whether an area looks like a good investment, and comparing lender scenarios for a specific listing. Built while pursuing a Real Estate License.

## What it does

- **Markets** — browse home-value trends (Zillow ZHVI) and economic indicators (FRED, Census ACS) by state, metro, or county.
- **Investment Scores** — a scikit-learn model predicts each region's likely 12-month home-price appreciation and surfaces it as a 0–100 score with a Good/Neutral/Caution label.
- **Listings & Scenarios** — save specific homes you're considering and compare lenders' quotes (rate, points, fees) side by side, with a national average rate for context.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # then fill in SECRET_KEY, FRED_API_KEY, CENSUS_API_KEY

createdb housing_analysis
flask db upgrade
```

`FRED_API_KEY` and `CENSUS_API_KEY` are free — sign up at the URLs in `.env.example`.

## Loading data

Run in order:

```bash
flask ingest-zillow            # loads the local CSVs in data/zillow_zhvi/ — no API key needed
flask ingest-fred               # national + state indicators — requires FRED_API_KEY
flask ingest-census --year 2022 # ACS 5-year demographics — requires CENSUS_API_KEY
flask train-model                # trains the investment-score model; only saves if it beats a naive baseline
flask score-regions              # scores every region with the current trained model
```

Re-run `flask ingest-zillow` whenever Zillow's CSVs are refreshed, and `flask score-regions` monthly as new data lands — it doesn't require retraining.

## Running the app

```bash
python app.py
```

Visit http://localhost:8080.

## Branding

Drop your logo/favicon files into `app/static/img/brand/` (see the README there for exact filenames) — the templates pick them up automatically.

## Architecture

See `app/` for the application package (models, blueprints, services, ML pipeline). Each blueprint (`dashboard`, `markets`, `listings`, `scenarios`, `investment`) owns its own routes and templates. `app/services/data_sources/` holds the Zillow/FRED/Census ingestion code; `app/services/mortgage.py` holds the loan-comparison math; `app/ml/` holds the feature engineering, training, and scoring pipeline.
