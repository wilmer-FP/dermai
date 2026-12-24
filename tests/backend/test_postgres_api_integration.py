"""
API y worker contra PostgreSQL, como en producción: la API encola y el worker procesa.

El worker es otro proceso (o usa otras conexiones), así que solo ve datos confirmados. Por eso cada
prueba usa una base de datos propia, con las migraciones aplicadas, que se elimina al terminar.
Se omite si DATABASE_URL no apunta a un PostgreSQL disponible.
"""

import os
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from typing import Any

import pgconveyor
import pytest
from alembic import command
from fastapi.testclient import TestClient
from PIL import Image as PILImage
from PIL import ImageDraw
from sqlalchemy import Engine, make_url, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from test_migrations import make_alembic_config

from app import worker as worker_module
from app.core.config import PROJECT_ROOT, Settings, get_settings
from app.core.database import get_db, make_engine
from app.main import app
from app.models import ModelVersion
from app.services import processing_service
from app.services.analysis_queue import ANALYZE_IMAGE, MAX_RUNS, AnalysisHandler
from app.services.storage import LocalStorage

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def server() -> Iterator[Engine]:
    url = Settings().database_url
    if not url or not url.startswith("postgresql"):
        pytest.skip("DATABASE_URL no apunta a PostgreSQL")
    engine = make_engine(url).execution_options(isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        engine.dispose()
        pytest.skip("PostgreSQL no disponible (¿docker compose up -d?)")
    yield engine
    engine.dispose()


@pytest.fixture
def database_url(server: Engine) -> Iterator[str]:
    name = f"dermai_test_{uuid.uuid4().hex[:12]}"
    with server.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    yield make_url(str(Settings().database_url)).set(database=name).render_as_string(hide_password=False)
    with server.connect() as connection:
        connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))


@pytest.fixture
def settings(database_url: str, tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None, app_env="testing", database_url=database_url, storage_path=tmp_path, ai_device="cpu"
    )


@pytest.fixture
def sessions(settings: Settings) -> Iterator[sessionmaker[Session]]:
    command.upgrade(make_alembic_config(str(settings.database_url)), "head")
    engine = make_engine(str(settings.database_url))
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def client(settings: Settings, sessions: sessionmaker[Session]) -> Iterator[TestClient]:
    def override_get_db() -> Iterator[Session]:
        with sessions() as session:
            yield session

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def run_worker(
    settings: Settings, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[], None]]:
    """Inicia el worker en un hilo: permite sustituir el pipeline para provocar fallos."""
    monkeypatch.setattr(worker_module, "get_sessionmaker", lambda: sessions)
    running: list[tuple[pgconveyor.Worker, threading.Thread]] = []

    def start() -> None:
        worker = worker_module.build_worker(settings)
        thread = threading.Thread(target=worker.run)
        thread.start()
        running.append((worker, thread))

    yield start
    for worker, _ in running:
        worker.stop()
    for _, thread in running:
        thread.join(20)
        assert not thread.is_alive()


@contextmanager
def worker_process(settings: Settings) -> Iterator[subprocess.Popen[bytes]]:
    """`python -m app.worker`, tal como se ejecuta en un servidor."""
    env = {**os.environ, "DATABASE_URL": str(settings.database_url), "STORAGE_PATH": str(settings.storage_path)}
    command_line = [sys.executable, "-m", "app.worker"]
    with subprocess.Popen(command_line, cwd=PROJECT_ROOT / "backend", env=env) as process:
        try:
            yield process
        finally:
            process.kill()


def wound_png() -> bytes:
    image = PILImage.new("RGB", (640, 480), (215, 170, 150))
    draw = ImageDraw.Draw(image)
    draw.ellipse((120, 100, 520, 380), fill=(190, 70, 70))
    draw.ellipse((220, 170, 420, 310), fill=(35, 30, 25))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def upload(client: TestClient) -> str:
    response = client.post("/api/v1/images", files={"file": ("herida.png", wound_png(), "image/png")})
    assert response.status_code == 201
    image_id: str = response.json()["id"]
    return image_id


def request_analysis(client: TestClient, image_id: str, model_id: str | None = None) -> str:
    response = client.post(f"/api/v1/images/{image_id}/analyses", json={"model_version_id": model_id})
    assert response.status_code == 202
    assert response.json()["status"] == "pending"
    analysis_id: str = response.json()["id"]
    return analysis_id


def get(client: TestClient, analysis_id: str) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"/api/v1/analyses/{analysis_id}").json()
    return body


def wait_for(client: TestClient, analysis_id: str, *statuses: str, timeout: float = 60) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while (body := get(client, analysis_id))["status"] not in statuses:
        assert time.monotonic() < deadline, f"el análisis sigue en {body['status']}"
        time.sleep(0.05)
    return body


def wait_until(condition: Callable[[], bool], timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def execute(sessions: sessionmaker[Session], statement: str, **params: Any) -> None:
    with sessions.begin() as db:
        db.execute(text(statement), params)


def get_job(sessions: sessionmaker[Session]) -> Any:
    with sessions() as db:
        return db.execute(text("SELECT id, state::text, attempt, errors FROM conveyor.jobs")).one()


def test_the_worker_process_completes_the_analysis(client, settings, tmp_path):
    image_id = upload(client)
    analysis_id = request_analysis(client, image_id)

    with worker_process(settings):
        analysis = wait_for(client, analysis_id, "completed", "failed")

    assert analysis["status"] == "completed", analysis["error_message"]
    assert analysis["necrotic_area_ratio"] == pytest.approx(0.25, abs=0.03)
    assert analysis["completed_at"].endswith(("Z", "+00:00"))  # fechas con zona horaria
    history = client.get("/api/v1/analyses", params={"status": "completed"}).json()
    assert [item["id"] for item in history["items"]] == [analysis_id]
    assert client.get(f"/api/v1/analyses/{analysis_id}/processed-image").status_code == 200

    assert client.delete(f"/api/v1/images/{image_id}").status_code == 204
    assert client.get(f"/api/v1/analyses/{analysis_id}").status_code == 404  # ON DELETE CASCADE
    assert list((tmp_path / "images").iterdir()) == []


def test_model_analysis_on_the_worker(client, sessions, run_worker, tmp_path):
    torch = pytest.importorskip("torch")
    from ai.models.classes import WOUNDTISSUE_CLASSES
    from ai.models.inference import save_checkpoint
    from ai.models.unet import UNetResNet18

    torch.manual_seed(0)
    weights = tmp_path / "modelo.pt"
    meta = {
        "name": "integration-model",
        "version": "0.0.1",
        "classes": [c.key for c in WOUNDTISSUE_CLASSES],
        "input_size": 64,
        "training_images": 13,
    }
    save_checkpoint(weights, UNetResNet18(num_classes=7), meta)
    with sessions.begin() as db:
        model = ModelVersion(name="integration-model", version="0.0.1", weights_path=str(weights), is_active=True)
        db.add(model)
        db.flush()
        model_id = str(model.id)

    analysis_id = request_analysis(client, upload(client), model_id)
    run_worker()
    analysis = wait_for(client, analysis_id, "completed", "failed")

    assert analysis["status"] == "completed", analysis["error_message"]
    assert analysis["model_version_id"] == model_id
    assert 0 <= analysis["confidence"] <= 1
    assert analysis["result"]["method"]["type"] == "model"


def test_a_rejected_request_enqueues_nothing(client, sessions):
    image_id = upload(client)
    unknown = {"model_version_id": str(uuid.uuid4())}
    assert client.post(f"/api/v1/images/{image_id}/analyses", json=unknown).status_code == 404
    with sessions() as db:
        assert db.scalar(text("SELECT count(*) FROM conveyor.jobs")) == 0
        assert db.scalar(text("SELECT count(*) FROM analyses")) == 0


def test_an_image_that_cannot_be_analyzed_is_not_retried(client, sessions, run_worker, tmp_path):
    analysis_id = request_analysis(client, upload(client))
    for path in (tmp_path / "images").iterdir():
        path.write_bytes(b"archivo corrupto")
    run_worker()

    analysis = wait_for(client, analysis_id, "completed", "failed")

    assert analysis["status"] == "failed"
    assert analysis["error_message"].startswith("No se pudo procesar la imagen. ")
    job = get_job(sessions)
    assert (job.state, job.attempt, job.errors) == ("succeeded", 1, [])


def test_an_unexpected_error_is_retried(client, sessions, run_worker, monkeypatch):
    calls: list[int] = []
    real = processing_service.analyze_image_bytes

    def fail_once(data: bytes) -> Any:
        calls.append(1)
        if len(calls) == 1:
            raise MemoryError("detalle interno")
        return real(data)

    monkeypatch.setattr(processing_service, "analyze_image_bytes", fail_once)
    analysis_id = request_analysis(client, upload(client))
    run_worker()

    wait_until(lambda: len(get_job(sessions).errors) == 1)
    assert get(client, analysis_id)["status"] == "pending"  # espera el siguiente intento
    execute(sessions, "UPDATE conveyor.jobs SET run_at = now()")  # sin esperar los segundos de backoff

    assert wait_for(client, analysis_id, "completed", "failed")["status"] == "completed"
    assert len(calls) == 2


def test_the_last_failed_run_marks_the_analysis_failed(client, sessions, run_worker, monkeypatch):
    def explode(_: bytes) -> Any:
        raise RuntimeError("detalle interno")

    monkeypatch.setattr(processing_service, "analyze_image_bytes", explode)
    analysis_id = request_analysis(client, upload(client))
    execute(sessions, "UPDATE conveyor.jobs SET attempt = :done", done=MAX_RUNS - 1)
    run_worker()

    analysis = wait_for(client, analysis_id, "completed", "failed")

    assert analysis["status"] == "failed"
    assert analysis["error_message"] == "No se pudo procesar la imagen."  # sin detalles internos
    wait_until(lambda: get_job(sessions).state == "discarded")
    assert [error["message"] for error in get_job(sessions).errors] == ["RuntimeError: detalle interno"]


def test_an_analysis_whose_workers_keep_dying_ends_as_failed(client, sessions, run_worker, monkeypatch):
    """Una imagen que mata al proceso (p. ej. sin memoria) no debe quedar `processing` para siempre."""
    runs: list[int] = []
    monkeypatch.setattr(processing_service, "analyze_image_bytes", lambda _: runs.append(1))
    analysis_id = request_analysis(client, upload(client))
    # Como si el worker que hacía la última ejecución hubiera muerto.
    execute(sessions, "UPDATE analyses SET status = 'processing'")
    execute(sessions, "UPDATE conveyor.jobs SET attempt = :done", done=MAX_RUNS - 1)
    execute(sessions, "SELECT * FROM conveyor.claim('analysis', 'dead', 1, interval '30 seconds')")
    execute(sessions, "UPDATE conveyor.jobs SET lease_expires_at = now() - interval '1 second'")
    run_worker()

    analysis = wait_for(client, analysis_id, "failed")

    assert analysis["error_message"] == "No se pudo procesar la imagen."
    assert runs == [], "el último intento solo registra el fallo"


def test_a_late_worker_does_not_touch_a_saved_result(client, sessions, run_worker, settings):
    analysis_id = request_analysis(client, upload(client))
    run_worker()
    saved = wait_for(client, analysis_id, "completed")
    late = pgconveyor.Job(get_job(sessions).id, ANALYZE_IMAGE, {"analysis_id": analysis_id})

    with pytest.raises(pgconveyor.JobLost):
        AnalysisHandler(sessions, LocalStorage(settings.storage_dir), "cpu")(late)

    assert get(client, analysis_id) == saved


def test_deleting_the_image_during_the_analysis_leaves_no_files(client, run_worker, monkeypatch, sessions, tmp_path):
    started, resume = threading.Event(), threading.Event()
    real = processing_service.analyze_image_bytes

    def wait_for_the_deletion(data: bytes) -> Any:
        started.set()
        assert resume.wait(20)
        return real(data)

    monkeypatch.setattr(processing_service, "analyze_image_bytes", wait_for_the_deletion)
    image_id = upload(client)
    request_analysis(client, image_id)
    run_worker()
    assert started.wait(20)

    assert client.delete(f"/api/v1/images/{image_id}").status_code == 204
    resume.set()

    wait_until(lambda: get_job(sessions).state == "succeeded")
    assert list((tmp_path / "images").iterdir()) == []


def test_the_migration_enqueues_interrupted_analyses(client, sessions, settings, run_worker):
    """Los análisis que dejó a medias la versión anterior, que procesaba dentro de la petición."""
    analysis_id = request_analysis(client, upload(client))
    config = make_alembic_config(str(settings.database_url))
    command.downgrade(config, "0002")
    execute(sessions, "UPDATE analyses SET status = 'processing'")

    command.upgrade(config, "head")
    run_worker()

    assert wait_for(client, analysis_id, "completed", "failed")["status"] == "completed"
