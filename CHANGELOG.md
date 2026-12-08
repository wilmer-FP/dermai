# Changelog

Notable changes to DermAI. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- The web interface was redesigned as a clinical assessment sheet: neutral surfaces and navy ink, so the tissue colors are the only saturated color on screen; an L-shaped photographic scale frames the analysed image; the result leads with the main figure and the tissue composition. Light and dark themes and the mobile layout were reworked, and the two stacked notices became compact strips.
- IBM Plex Sans, Sans Condensed and Mono are bundled with the application instead of relying on system fonts. No font is loaded from a third-party server, so the browser-only demo still makes no external requests.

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

[0.2.0]: https://github.com/wilmer-FP/dermai/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/wilmer-FP/dermai/releases/tag/v0.1.0
