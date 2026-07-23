"""Shared helpers used by every data-source ingestion module (zillow/fred/census).

Not a "pluggable data source" abstraction -- there's no interface here, just the one bit of
logic (batched, idempotent MarketFactor upserts) that would otherwise be copy-pasted three
times with three chances to drift out of sync.
"""

from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.extensions import db
from app.models import MarketFactor

_UPSERT_BATCH_SIZE = 5000


def upsert_market_factors(rows: list[dict], progress=None) -> int:
    """Upsert MarketFactor rows in batches, keyed on (region_id, source, series_code, as_of_date).

    Re-ingesting the same source data is always safe: matching rows get their `value`/`unit`
    refreshed in place (sources do occasionally revise historical figures) rather than
    creating duplicates.
    """
    if not rows:
        return 0

    total_batches = (len(rows) + _UPSERT_BATCH_SIZE - 1) // _UPSERT_BATCH_SIZE
    for i, start in enumerate(range(0, len(rows), _UPSERT_BATCH_SIZE), start=1):
        batch = rows[start : start + _UPSERT_BATCH_SIZE]
        stmt = pg_insert(MarketFactor.__table__).values(batch)
        stmt = stmt.on_conflict_do_update(
            index_elements=["region_id", "source", "series_code", "as_of_date"],
            set_={"value": stmt.excluded.value, "unit": stmt.excluded.unit},
        )
        db.session.execute(stmt)
        if progress and (i % 20 == 0 or i == total_batches) and total_batches > 1:
            progress(f"  upserted MarketFactor batch {i}/{total_batches}")
    db.session.commit()
    return len(rows)
