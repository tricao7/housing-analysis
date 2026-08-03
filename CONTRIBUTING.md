# Contributing

Thank you for improving Housing Intelligence Workspace. This project is a private research
tool for residential-market and property decisions; correctness, provenance, and user privacy
matter more than feature count.

By submitting a contribution, you agree to license it under the repository's [Apache-2.0
License](LICENSE).

## Before opening a pull request

1. Discuss larger product or data-source changes in an issue first.
2. Keep browser routes thin and move reusable logic into `app/services/`.
3. Add focused tests for new behavior. Use PostgreSQL for migrations/upsert or enum behavior;
   SQLite is suitable only for unit tests that do not depend on PostgreSQL semantics.
4. Run:

   ```bash
   python -m pytest -q
   python -m ruff check app tests config.py
   python -m compileall -q app
   ```

5. For schema changes, write and review both upgrade and downgrade behavior. CI applies every
   migration on PostgreSQL, downgrades to base, then upgrades again; never test that rollback flow
   against a live workspace database.

## Data-source contributions

- Use only sources whose license and terms permit the intended use.
- Retain source URL, observation date, release/version, geography, and refresh metadata.
- Make missing or stale data visible; never replace it with an optimistic estimate.
- Do not ingest owner names, personal contact information, borrower-level mortgage records, or
  other personal data. County parcel adapters must use an explicit field allowlist.
- Add a fixture or mocked response covering pagination, idempotency, unavailable-source behavior,
  and geography mapping.

## Scope and quality bar

Features must improve a user’s ability to select a market, underwrite a property, retain a
decision record, or verify evidence. Predictions remain decision support, never guarantees or
financial advice. Preserve chronological validation and publication lags in any model work.
