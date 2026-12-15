"""The scheduler's daily retention job. A later run resumes any unfinished batches (J7)."""

import dramatiq

from app.application.retention.run import run_retention_once
from app.infrastructure.config import load_settings
from app.infrastructure.db import run_with_worker_session


@dramatiq.actor(queue_name="default", max_retries=0)
def run_retention() -> None:
    settings = load_settings()
    run_with_worker_session(lambda factory: run_retention_once(factory, settings), settings)
