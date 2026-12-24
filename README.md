# DermAI

Experimental web prototype that analyzes photographs of skin lesions and estimates how much of the lesion shows visual features associated with **necrotic tissue**. It combines an OpenCV heuristic with a small U-Net segmentation model, and runs either behind a FastAPI backend or entirely in the browser.

> **Not a medical device.** DermAI is an educational and experimental prototype. It has not been clinically validated, does not provide a diagnosis and must not be used for clinical decisions.

**Live demo:** <https://wilmer-fp.github.io/dermai/> — runs fully in your browser; photos are never uploaded to a server.
· [Leer en español](README.es.md)

![Analysis result for a synthetic test image: processed image with the analyzed region, and the color composition of the lesion](docs/images/analysis-result.png)

<sub>Synthetic test image; no patient data. The interface is currently in Spanish.</sub>

## Problem

Visual assessment of wounds, and of necrotic tissue in particular, depends heavily on the observer's experience and varies between evaluators. DermAI explores whether image processing and deep learning can extract color, texture, border and area features **reproducibly**, so these patterns can be studied in a controlled research setting.

## Features

- **Safe uploads (JPG/PNG):** the real file content is validated, not just its extension, and metadata (EXIF, GPS, PNG text) is stripped.
- **Two analysis methods, chosen explicitly** (no silent fallback from one to the other):
  - **OpenCV heuristic:** normalizes size and color, separates the lesion from the surrounding skin and classifies pixels by color in CIELAB.
  - **Experimental model:** U-Net with a ResNet-18 encoder that segments 6 wound tissue types. A proof of concept trained on 13 public images.
- **Explained results:** share of the lesion compatible with necrotic tissue, composition by tissue, processed image with legend and embedded disclaimer, color/texture (GLCM)/border/shape features and photo quality warnings.
- **History:** paginated and filterable, with re-analysis and full deletion of an image and its analyses.
- **Two run modes:**
  - **Server:** React frontend + FastAPI + PostgreSQL.
  - **Browser only:** the trained model exported to ONNX (ONNX Runtime Web) or the heuristic ported to TypeScript + OpenCV.js, with data stored in IndexedDB. This is what the public demo uses.
- **Reproducible training:** configuration, library versions, seed and data hashes are recorded; cross-validation against the heuristic; model card and model version registry in the database.

## Model results (proof of concept)

| 5-fold cross-validation (13 images) | Model | Heuristic |
|---|---|---|
| Foreground Dice, mean per fold | 0.69 ± 0.18 | — |
| Foreground Dice, aggregated | 0.87 | 0.20 |
| Mean absolute error of the necrotic ratio | 0.017 | 0.139 |

With 13 images these numbers are **not representative**. The model fails on photos that include healthy skin and its confidence is not calibrated. Details in [docs/model.md](docs/model.md).

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite 7, React Router 7; OpenCV.js 5, ONNX Runtime Web and IndexedDB in browser mode |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic |
| Database | PostgreSQL 16 (Docker); SQLite for the optional hosted API demo |
| Image processing | OpenCV 5, NumPy, Pillow |
| Machine learning | PyTorch 2.11, torchvision; ONNX export |
| Quality | pytest, Vitest + Testing Library, ruff, mypy, TypeScript, CodeQL, Dependabot |

## Architecture

```
┌──────────────────┐  HTTP/JSON (proxy /api)  ┌──────────────────────┐   SQL   ┌──────────────┐
│ Frontend         │ ───────────────────────▶ │ FastAPI backend      │ ──────▶ │ PostgreSQL   │
│ React + TS (Vite)│ ◀─────────────────────── │ api · services       │ ◀────── │ (Docker)     │
└──────────────────┘   202, then polls        └──────────────────────┘         └──────┬───────┘
                                                                          job queue   │
                                                         ┌────────────────────────────┘
                                              ┌──────────▼───────────┐
                                              │ Analysis worker      │
                                              │ python -m app.worker │
                                              └──────────┬───────────┘
                                                         │ Python package
                                     ┌───────────────────┼────────────────────┐
                                     ▼                   ▼                    ▼
                           ┌──────────────────┐ ┌──────────────────┐ ┌────────────────┐
                           │ ai/preprocessing │ │ ai/models        │ │ storage/       │
                           │ OpenCV           │ │ PyTorch (U-Net)  │ │ images         │
                           └──────────────────┘ └──────────────────┘ └────────────────┘
```

Requesting an analysis stores it as `pending` and enqueues a job in the same transaction. A separate worker process runs the analysis and commits the result together with the end of the job, so a crash never loses an analysis or leaves it half done; it is retried. The queue is [pgconveyor](https://github.com/wilmer-FP/pgconveyor), which lives in the same PostgreSQL database.

The backend follows a layered layout (`api` → `services` → `models`/`schemas`). In browser mode, chosen at build time, the frontend's data client (`services/api.ts`) sends every call to a local implementation (`services/localBackend.ts`) instead of the API, so the pages are the same in both modes. More in [docs/architecture.md](docs/architecture.md).

## Repository layout

```
dermai/
├── backend/        # REST API: app/ (api, core, models, schemas, services, cli) and alembic/
├── frontend/       # React + TypeScript app; scripts/fetch-model.mjs downloads the ONNX model
├── ai/             # preprocessing (heuristic), models (U-Net), evaluation, experiments
├── tests/          # backend and ai tests (frontend tests live next to their code)
├── deploy/         # optional Hugging Face Space for the API
├── scripts/        # Windows PowerShell helpers, model export, fixtures
├── docs/           # documentation (Spanish)
├── pyproject.toml  # Python package, dependencies and tool settings
└── Makefile        # Linux/macOS tasks
```

## Getting started

Requirements: Python 3.12+, Node.js 22+ and Docker. PyTorch is optional (only for the experimental model on the server).

**Linux / macOS**

```bash
make install        # Python package (editable) + frontend dependencies
make db-up          # creates .env with a random password and starts PostgreSQL 16
make migrate
make api            # http://127.0.0.1:8000 (OpenAPI docs at /docs)
make worker         # runs the analyses, in another terminal
make web            # http://127.0.0.1:5173, in another terminal
```

**Windows (PowerShell)**

```powershell
py -3.12 -m venv backend\.venv; .\backend\.venv\Scripts\python -m pip install -e ".[dev]"
powershell -ExecutionPolicy Bypass -File scripts\db-init.ps1
cd backend; .\.venv\Scripts\python -m alembic upgrade head; cd ..
npm install --prefix frontend
.\backend\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload   # terminal 1
cd backend; .\.venv\Scripts\python -m app.worker                                  # terminal 2
npm run dev --prefix frontend                                                     # terminal 3
```

Optional pieces:

- **Browser model:** `npm run fetch-model --prefix frontend` downloads the ONNX model (55 MB) from its GitHub Release and verifies its SHA-256. The weights are not stored in Git.
- **Server-side model:** `make install-ml` (or the PyTorch commands in [docs/installation.md](docs/installation.md)), then train and register a model.

Full guide, CUDA setup and troubleshooting: [docs/installation.md](docs/installation.md).

## Tests

```bash
make check          # ruff, mypy, tsc, pytest, Vitest and the production build
```

On Windows: `powershell -ExecutionPolicy Bypass -File scripts\test-all.ps1`.

The suites cover the API and services, PostgreSQL integration (run when `DATABASE_URL` points to PostgreSQL), a miniature end-to-end training run, privacy (EXIF/GPS removal), robustness and demo mode, and **parity between the browser and Python pipelines** on synthetic images (the tests require at least 99 % identical labels for the heuristic and 99.9 % for the model). CI runs everything on every push and pull request, with PostgreSQL as a service container. Strategy and known gaps: [docs/testing.md](docs/testing.md).

## Documentation

Detailed documentation is in Spanish.

| Document | Content |
|---|---|
| [Installation](docs/installation.md) | Step-by-step setup and troubleshooting |
| [Deployment](docs/deployment.md) | Free browser-only demo on GitHub Pages; model hosting; optional API deployment |
| [Architecture](docs/architecture.md) | Components, communication and flow |
| [Database](docs/database.md) | Entity-relationship model, migrations, PostgreSQL in Docker |
| [REST API](docs/api.md) | Endpoints, validation, responses and errors |
| [Frontend](docs/frontend.md) | Views, API connection and structure |
| [Image processing](docs/image-processing.md) | OpenCV pipeline, color classification and features |
| [Experimental model](docs/model.md) | Data review, U-Net, training, results and limitations |
| [Testing](docs/testing.md) | Strategy, coverage and what is not covered |
| [Limitations](docs/limitations.md) | Clinical, technical, bias and privacy limitations |
| [Ethics](docs/ethics.md) | Non-diagnostic use, privacy, licenses, fairness and safety |
| [Scope](docs/project-scope.md) · [Roadmap](docs/development-roadmap.md) | Goals, success criteria and stages |
| [Changelog](CHANGELOG.md) | Notable changes per version |

## Limitations

- **Clinical:** no clinical validation; "compatible with necrotic tissue" means "dark-colored" for the heuristic, or "similar to what the model saw labeled as necrosis".
- **Data:** the model was trained on 13 images (2 with necrosis); its metrics are not representative and its confidence is not calibrated.
- **Bias:** performance has not been measured across skin tones, cameras or lighting.
- **Security:** the server mode has no authentication and must not be exposed to the internet outside demo mode. The public demo has no server at all.
- **Processing:** without PostgreSQL (the SQLite demo image) analyses run inside the API process, with no retries.

Full list: [docs/limitations.md](docs/limitations.md).

## License

- **Code:** [MIT](LICENSE).
- **Model weights and the WoundTissue dataset:** CC BY-NC-SA 4.0 (non-commercial), separate from the MIT license. The dataset is not distributed. The verified ONNX model is published as a GitHub Release asset with its [license and attribution](frontend/public/models/dermai/NOTICE.md).

## Credits

- **WoundTissue** dataset: M. A. Kabir, N. Roy, M. E. Hossain, J. Featherston and S. Ahmed, *Deep Learning for Wound Tissue Segmentation: A Comprehensive Evaluation using A Novel Dataset*, arXiv:2502.10652, 2025. CC BY-NC-SA 4.0: the model trained on it may only be used for non-commercial purposes.
- ResNet-18 encoder initialized from torchvision. PyTorch/torchvision (BSD-3-Clause), ONNX Runtime (MIT), OpenCV (Apache 2.0), FastAPI (MIT), React (MIT), IBM Plex fonts (SIL OFL 1.1). The torchvision code license grants no rights over ImageNet images; see its official notice and the model's `NOTICE.md`.
