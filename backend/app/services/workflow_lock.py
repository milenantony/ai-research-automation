from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session


# Both the API transaction and the worker use the same PostgreSQL lock key.
LOCK_KEY = "hashtextextended('paperx-workflow:' || :job, 0)"


def lock_workflow_request(db: Session, job_id: UUID) -> bool:
    return db.scalar(text(f"SELECT pg_try_advisory_xact_lock({LOCK_KEY})"), {"job": str(job_id)})
