"""Worker de análisis: procesa en segundo plano los análisis que encola la API.

Ejecución (desde la carpeta backend/):
    .venv\\Scripts\\python -m app.worker

Necesita PostgreSQL. Se pueden iniciar varios a la vez; con Ctrl+C termina los análisis en curso.
"""

import logging
import signal
import sys

import pgconveyor

from app.core.config import Settings, get_settings
from app.core.database import get_sessionmaker
from app.core.logging import setup_logging
from app.services.analysis_queue import ANALYZE_IMAGE, QUEUE, AnalysisHandler
from app.services.storage import LocalStorage

logger = logging.getLogger("dermai")


def build_worker(settings: Settings) -> pgconveyor.Worker:
    if not (settings.database_url or "").startswith("postgresql"):
        raise ValueError(
            "El worker necesita PostgreSQL en DATABASE_URL. Con SQLite, la propia API procesa los análisis."
        )
    handler = AnalysisHandler(get_sessionmaker(), LocalStorage(settings.storage_dir), settings.ai_device)
    return pgconveyor.Worker(
        str(settings.database_url),
        {ANALYZE_IMAGE: handler},
        queue=QUEUE,
        concurrency=settings.analysis_concurrency,
    )


def main() -> int:
    settings = get_settings()
    setup_logging(settings.log_level)
    try:
        worker = build_worker(settings)
    except ValueError as exc:
        logger.error("%s", exc)
        return 1
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: worker.stop())
    worker.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
