"""Cola de análisis: en PostgreSQL, los procesa el worker (`python -m app.worker`)."""

import logging
import uuid

import pgconveyor
from sqlalchemy.orm import Session, sessionmaker

from app.models import Analysis
from app.services.processing_service import fail_analysis, process_analysis, requeue_analysis
from app.services.storage import LocalStorage

logger = logging.getLogger("dermai")

QUEUE = "analysis"
ANALYZE_IMAGE = "dermai.analyze_image"

# The pipeline runs at most MAX_RUNS times. The job has one attempt more, which only records the
# failure: it is reached when the last run did not even return (process killed, out of memory), and
# without it the analysis would stay `processing` forever.
MAX_RUNS = 3
MAX_ATTEMPTS = MAX_RUNS + 1


def uses_queue(db: Session) -> bool:
    """La cola vive en PostgreSQL. Con SQLite (demo desplegada) procesa la propia API."""
    return db.get_bind().dialect.name == "postgresql"


def enqueue_analysis(db: Session, analysis: Analysis) -> None:
    """Encola el análisis en la transacción de quien llama: o se guardan los dos, o ninguno."""
    pgconveyor.enqueue(
        db, ANALYZE_IMAGE, {"analysis_id": str(analysis.id)}, queue=QUEUE, max_attempts=MAX_ATTEMPTS
    )


class AnalysisHandler:
    """Ejecuta los trabajos `dermai.analyze_image`.

    El resultado y el fin del trabajo se guardan en una sola transacción (`job.complete`), así que
    un worker que perdió el trabajo no puede guardar nada.
    """

    def __init__(self, sessions: sessionmaker[Session], storage: LocalStorage, device: str) -> None:
        self.sessions = sessions
        self.storage = storage
        self.device = device

    def __call__(self, job: pgconveyor.Job) -> None:
        analysis_id = uuid.UUID(job.args["analysis_id"])
        with self.sessions() as db:
            if job.attempt > MAX_RUNS:
                fail_analysis(db, analysis_id, before_commit=job.complete)
                return
            try:
                process_analysis(db, self.storage, analysis_id, self.device, before_commit=job.complete)
            except pgconveyor.JobInterrupted:
                raise
            except Exception as exc:
                db.rollback()
                if job.attempt < MAX_RUNS:
                    requeue_analysis(db, analysis_id)
                    raise
                fail_analysis(db, analysis_id)
                raise pgconveyor.Cancel(f"{type(exc).__name__}: {exc}") from exc


def process_without_queue(
    sessions: sessionmaker[Session], storage: LocalStorage, analysis_id: uuid.UUID, device: str
) -> None:
    """Procesa el análisis en este mismo proceso, sin reintentos."""
    with sessions() as db:
        try:
            process_analysis(db, storage, analysis_id, device)
        except Exception:
            logger.exception("Error inesperado procesando el análisis %s", analysis_id)
            db.rollback()
            fail_analysis(db, analysis_id)
