"""Auditable records for scheduled public-data refresh jobs."""

import enum
from datetime import datetime

from app.extensions import db


class RefreshStatus(str, enum.Enum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class DataRefreshRun(db.Model):
    """One invocation of the refresh worker, shown in the workspace for data provenance."""

    __tablename__ = "data_refresh_runs"

    id = db.Column(db.Integer, primary_key=True)
    started_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(
        db.Enum(RefreshStatus, values_callable=lambda enum_cls: [item.value for item in enum_cls]),
        nullable=False,
        default=RefreshStatus.RUNNING,
    )
    sources = db.Column(db.JSON, nullable=False, default=dict)
    error = db.Column(db.Text, nullable=True)

    def finish(self, status: RefreshStatus, sources: dict, error: str | None = None) -> None:
        self.status = status
        self.sources = sources
        self.error = error
        self.completed_at = datetime.utcnow()
