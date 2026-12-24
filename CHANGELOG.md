# Changelog

Notable changes to DermAI. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- PyTorch 2.16 and torchvision 0.29. PyTorch no longer publishes CUDA 12.8 builds, so GPU installations use the CUDA 13.2 index. The published model is unchanged.
- The interface is built with Vite 8 and tested with Vitest 5.
- FastAPI, Uvicorn, psycopg, python-multipart, React Router and the development tools were updated.

## [0.3.0] - 2026-12-24

Analyses run in the background, on a job queue in PostgreSQL. The analysis methods and the model are unchanged.

### Added

- Analyses run in the background. `POST /images/{id}/analyses` stores the analysis and enqueues a job in the same transaction, and a separate process, `python -m app.worker`, runs it. Unexpected errors are retried, a worker that dies is replaced, and an analysis always ends as `completed` or `failed`. The queue is [pgconveyor](https://github.com/wilmer-FP/pgconveyor), in the same PostgreSQL database.
- The result page waits for the analysis and shows it without reloading, and says so when the queue does not advance.
- `ANALYSIS_CONCURRENCY` sets how many analyses each worker runs at once (2 by default), and `make worker` starts one.

### Changed

- **Breaking:** `POST /images/{id}/analyses` returns `202 Accepted` with the analysis still `pending` and its URL in `Location`, instead of `201` with the result. Clients must poll that URL.
- **Breaking:** the server mode needs the worker process and migration `0003`, which also enqueues the analyses that an earlier version left unfinished. With SQLite (the demo image) there is no worker: the API runs each analysis after responding.
- The web interface was redesigned as a clinical assessment sheet: neutral surfaces and navy ink, so the tissue colors are the only saturated color on screen; an L-shaped photographic scale frames the analysed image; the result leads with the main figure and the tissue composition. Light and dark themes and the mobile layout were reworked, and the two stacked notices became compact strips.
- IBM Plex Sans, Sans Condensed and Mono are bundled with the application instead of relying on system fonts. No font is loaded from a third-party server, so the browser-only demo still makes no external requests.

### Fixed

- Deleting an image while it is being analyzed also deletes the processed image.
- The error message of an analysis no longer includes the server path of a missing file.
- The notice stamped on processed images shows its accented letters; they were drawn as boxes. Images processed before keep the old text until they are analyzed again.

### Security

- Vite 7.3.8 and jsdom 31, which clear the four open advisories of the development tools (`npm audit` reports none). No production dependency was affected.

## [0.2.0] - 2026-12-06

Engineering hardening release. The analysis methods and the model are unchanged.

### Changed

- The browser ONNX model (55 MB) is no longer stored in Git. It is published as a GitHub Release asset (`model-v0.1.0`) and `npm run fetch-model` downloads it and verifies its SHA-256 against `manifest.json`.
- Python dependencies and tool settings moved to a root `pyproject.toml`. Install with `pip install -e ".[dev]"`; `backend/requirements*.txt`, `ai/requirements-export.txt` and `pytest.ini` were removed. PyTorch is still installed from `ai/requirements.txt`.
- The backend imports the `ai` package through the editable install instead of modifying `sys.path`.
- The project version is defined once per runtime: `backend/app/__init__.py` (API and Python package) and `frontend/package.json` (browser mode).
- English `README.md`; the Spanish version moved to `README.es.md`.

### Added

- mypy type checking for `backend/app` and `ai`, locally and in CI.
- PostgreSQL 16 service container in CI, so the integration tests run on every push and pull request.
- CodeQL analysis for Python and TypeScript, and weekly Dependabot updates for pip, npm and GitHub Actions.
- `Makefile` for Linux and macOS, and `scripts/init_env.py` to create `.env` with a random database password.

### Fixed

- PostgreSQL sessions are pinned to UTC; timestamps previously followed the server's `TimeZone` setting.
- Outdated documentation: browser demo capabilities, supported Node.js version and an encoding error in `frontend/package.json`.

### Security

- All GitHub Actions are pinned to full commit SHAs.

## [0.1.0] - 2026-11-23

First public version: FastAPI backend with PostgreSQL, React frontend, OpenCV heuristic, experimental U-Net model (PyTorch and ONNX), browser-only demo on GitHub Pages, documentation and tests.

[0.3.0]: https://github.com/wilmer-FP/dermai/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/wilmer-FP/dermai/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/wilmer-FP/dermai/releases/tag/v0.1.0
