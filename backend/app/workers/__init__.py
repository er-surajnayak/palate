"""Background worker package."""

from backend.app.workers.ingestion_worker import IngestionJobWorker

__all__ = ["IngestionJobWorker"]
