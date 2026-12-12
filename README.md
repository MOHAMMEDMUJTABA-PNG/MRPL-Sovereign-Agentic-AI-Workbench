# MRPL — Sovereign On-Premise Agentic AI Workbench

An independent prototype of a local-first AI workbench for exploring document search, retrieval-augmented generation (RAG), and agent workflows. This repository contains a React/Vite frontend and a FastAPI backend.

> **Independent project:** This project is not affiliated with, endorsed by, or an official product of Mangalore Refinery and Petrochemicals Limited (MRPL). References to MRPL describe the intended project domain only.

## Current implementation

The repository currently includes:

- A React 19 and Vite frontend with nine workspace pages. Some pages and data still use mock/demo content.
- A FastAPI backend with document upload and processing routes, RAG query and health routes, and agent/fleet routes.
- PDF/image text extraction, OCR-related processing, chunking, and local embedding code.
- PostgreSQL/pgvector storage and retrieval code, plus an in-memory fallback that is not durable across server restarts.
- LangGraph-based agent workflows and a local Ollama model configuration.

These are descriptions of code present in the repository, not claims that the complete system has been deployed or independently verified.

## Known limitations and safety

- Several frontend views still use mock data; not every screen is connected to a live backend.
- The agent action store is in memory. It is not a persistent, production audit ledger.
- The agent approval UI can show an approval or rejection locally even when the backend request fails. Do not use it for real operational sign-off.
- The backend currently allows wildcard CORS origins with credentials. This configuration is not suitable for production exposure.
- This repository does not demonstrate a verified physical air gap, zero network egress, production authentication, role-based access control, encryption at rest, or a production OT deployment.
- Do not use this prototype to make or execute plant, safety, or process-control decisions.
- Never commit `.env` files, credentials, private keys, confidential plant documents, or unreviewed test data.

## Requirements

- Node.js 20.19+ or 22.12+ and npm (required by the Vite version used here).
- Python 3.13 is referenced in the project notes; the supported Python range has not been independently verified in this preparation review.
- PostgreSQL with the pgvector extension for persistent vector storage.
- Ollama and the configured model for local LLM inference.

PostgreSQL and Ollama are needed for the corresponding live backend functions. The frontend can start without them, but live features will not work.

## Frontend setup

From the repository root, run:

```powershell
cd frontend
npm ci
npm run dev
```

To check the frontend:

```powershell
npm run lint
npm run build
```

The frontend defaults to `http://127.0.0.1:8000` for its backend. To override this locally, set `VITE_API_BASE_URL` in an untracked local environment file such as `frontend/.env.local`.

## Backend setup

From the repository root, create and activate a Python virtual environment, then install the pinned dependencies:

```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Create `backend/.env` locally and configure the database and model settings. Do not commit this file. Common settings include:

- `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD`
- `DATABASE_URL` (optional alternative to individual PostgreSQL settings)
- `OLLAMA_URL` and `OLLAMA_MODEL`
- `EMBEDDING_MODEL` and `VECTOR_DIM`

Set a strong database password explicitly; do not rely on the application's development fallback. Start the API from the `backend` directory:

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The interactive API documentation is available at `http://127.0.0.1:8000/docs` while the local server is running.

## Tests

From the `backend` directory, run the default test selection:

```powershell
python -m pytest -q
```

The repository's pytest configuration excludes tests marked `integration` by default. Integration tests may require PostgreSQL/pgvector, Ollama, model weights, and test documents. To explicitly run the integration-marked tests:

```powershell
python -m pytest -m integration -o addopts=
```

The sample PDF under `backend/tests/samples/` is used by tests. Confirm it is safe to publish before including it in a public repository. Test results should be run and recorded in the environment where the project will be used; this README does not claim that tests have passed.

## Project documents

The `resources/` directory contains project requirements, architecture, design, terminology, and operational-rule documents. These describe intended designs and requirements; they should not be read as proof that every described feature is implemented.
