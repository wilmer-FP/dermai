"""Ejecución del análisis: heurística de OpenCV (ai/preprocessing) o modelo entrenado (ai/models)."""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from ai.preprocessing import AnalysisOutput, ImageDecodeError, analyze_image_bytes, encode_png
from app.core.config import PROJECT_ROOT
from app.models import Analysis, AnalysisStatus, ModelVersion
from app.services.storage import LocalStorage
from app.services.watermark import stamp_disclaimer

logger = logging.getLogger("dermai")

PROCESSING_ERROR = "No se pudo procesar la imagen."

BeforeCommit = Callable[[Session], None]


class ModelUnavailableError(RuntimeError):
    """El modelo no se puede usar (PyTorch no instalado, pesos ausentes o dañados)."""


def processed_filename(analysis: Analysis) -> str:
    return f"{analysis.id.hex}_processed.png"


def resolve_weights_path(model_version: ModelVersion) -> Path:
    if not model_version.weights_path:
        raise ModelUnavailableError("La versión de modelo no tiene archivo de pesos.")
    path = Path(model_version.weights_path)
    path = path if path.is_absolute() else PROJECT_ROOT / path
    if not path.is_file():
        raise ModelUnavailableError("No se encuentra el archivo de pesos del modelo.")
    return path


def analyze_with_model_version(data: bytes, model_version: ModelVersion, device: str) -> AnalysisOutput:
    weights = resolve_weights_path(model_version)
    try:
        from ai.models.inference import analyze_bytes_with_model, load_model_cached
    except ImportError as exc:  # PyTorch no instalado en este entorno
        raise ModelUnavailableError("PyTorch no está instalado en el servidor.") from exc
    try:
        loaded = load_model_cached(weights, device)
    except Exception as exc:
        raise ModelUnavailableError("No se pudo cargar el modelo.") from exc
    return analyze_bytes_with_model(data, loaded)


def process_analysis(
    db: Session,
    storage: LocalStorage,
    analysis_id: uuid.UUID,
    device: str = "cpu",
    before_commit: BeforeCommit | None = None,
) -> None:
    """Procesa la imagen del análisis y guarda métricas, características y visualización.

    Sin versión de modelo se usa la heurística (sin confianza); con versión de modelo, la
    inferencia de PyTorch (con confianza no calibrada). El estado pasa a `processing` y después a
    `completed`, o a `failed` si la imagen o el modelo no permiten analizarla: repetir no ayudaría.
    Si el análisis ya tiene resultado, o se eliminó, no hay nada que hacer.

    Cualquier otro error se propaga y deja el análisis en `processing`; quien llama decide si lo
    reintenta. `before_commit` se ejecuta en la transacción que guarda el resultado.
    """
    analysis = _lock_unfinished(db, analysis_id)
    if analysis is None:
        return _commit(db, before_commit)
    analysis.status = AnalysisStatus.PROCESSING
    source, model_version = analysis.image.stored_filename, analysis.model_version
    db.commit()  # no transaction stays open during the inference

    output: AnalysisOutput | None = None
    error = PROCESSING_ERROR
    try:
        data = storage.path_for(source).read_bytes()
        if model_version is not None:
            output = analyze_with_model_version(data, model_version, device)
        else:
            output = analyze_image_bytes(data)
    except (ModelUnavailableError, ImageDecodeError, ValueError) as exc:
        logger.warning("Análisis %s fallido: %s", analysis_id, exc)
        error = f"{PROCESSING_ERROR} {exc}".strip()

    analysis = _lock_unfinished(db, analysis_id)
    if analysis is None:
        return _commit(db, before_commit)
    if output is None:
        _set_failed(analysis, error)
        return _commit(db, before_commit)

    # Written while the row is locked: if the image is being deleted, delete_image waits for this
    # transaction and then removes the file too.
    analysis.processed_image_filename = processed_filename(analysis)
    storage.save(analysis.processed_image_filename, encode_png(stamp_disclaimer(output.overlay)))
    analysis.status = AnalysisStatus.COMPLETED
    analysis.necrotic_area_ratio = output.necrotic_area_ratio
    analysis.confidence = output.confidence
    analysis.result = output.result
    analysis.completed_at = datetime.now(UTC)
    _commit(db, before_commit)
    logger.info(
        "Análisis %s completado con %s (área compatible con necrosis: %.4f)",
        analysis_id,
        output.result.get("method", {}).get("name"),
        output.necrotic_area_ratio,
    )


def fail_analysis(db: Session, analysis_id: uuid.UUID, before_commit: BeforeCommit | None = None) -> None:
    """Da el análisis por fallido, sin detalles internos, salvo que ya tenga resultado."""
    analysis = _lock_unfinished(db, analysis_id)
    if analysis is not None:
        _set_failed(analysis, PROCESSING_ERROR)
    _commit(db, before_commit)


def requeue_analysis(db: Session, analysis_id: uuid.UUID) -> None:
    """Vuelve a `pending` mientras espera el siguiente intento, salvo que ya tenga resultado."""
    analysis = _lock_unfinished(db, analysis_id)
    if analysis is not None:
        analysis.status = AnalysisStatus.PENDING
    db.commit()


def _lock_unfinished(db: Session, analysis_id: uuid.UUID) -> Analysis | None:
    """Bloquea la fila del análisis. Devuelve None si ya tiene resultado o se eliminó.

    Un worker que perdió su trabajo puede llegar tarde: nunca debe tocar un resultado guardado.
    """
    analysis = db.get(Analysis, analysis_id, with_for_update=True, populate_existing=True)
    if analysis is None or analysis.status in (AnalysisStatus.COMPLETED, AnalysisStatus.FAILED):
        return None
    return analysis


def _set_failed(analysis: Analysis, message: str) -> None:
    analysis.status = AnalysisStatus.FAILED
    analysis.error_message = message
    analysis.completed_at = datetime.now(UTC)


def _commit(db: Session, before_commit: BeforeCommit | None) -> None:
    if before_commit is not None:
        db.flush()
        before_commit(db)
    db.commit()
