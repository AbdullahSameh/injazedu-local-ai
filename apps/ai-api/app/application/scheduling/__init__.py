"""The periodic-work scheduler's generic parts (PF-M1a, contracts/scheduler.md): the job type and
its validation, the Redis lease and claims, and one cycle. The registry of jobs is assembled in the
composition root `app/scheduler_main.py` (research D-PF-06)."""

from app.application.scheduling.registry import JobSpec, validate_registry

__all__ = ["JobSpec", "validate_registry"]
