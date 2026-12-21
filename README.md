# PaperX

PaperX helps researchers discover academic papers, review evidence for research gaps, and export cited PDF reports.

## Features

- Search arXiv and Semantic Scholar.
- Refine topics and summarize papers with Gemini.
- Retrieve PDF passages with pgvector and fall back to abstracts.
- Review proposed gaps and supporting quotes.
- Save research jobs and export reports as PDFs.

## Architecture

```mermaid
flowchart LR
    UI["React / Vite"] --> API["FastAPI"]
    API <--> DB[("PostgreSQL + pgvector")]
    API <--> AI["Gemini API"]
    API <--> Papers["arXiv / Semantic Scholar"]
    API --> PDF["Source PDFs"]
```

## Run locally

Requirements are Python 3.13, uv, PostgreSQL with pgvector, and Node.js 24.

### Backend (Linux / WSL)

From the repository root, install dependencies and create the local configuration.

```bash
cd backend
uv python install 3.13
uv venv --python 3.13 .venv-wsl
source .venv-wsl/bin/activate
uv pip install -r requirements.txt
cp -n .env.example .env
```

Set `DATABASE_URL`, `GEMINI_API_KEY`, and `GEMINI_MODEL` in `backend/.env`. Create the PostgreSQL database and enable pgvector before continuing. The commands below use `paperx_demo` on port `5433` with user `paperx`. Adjust them to match your database.

```bash
python -m alembic upgrade head
psql -h 127.0.0.1 -p 5433 -U paperx -d paperx_demo -v ON_ERROR_STOP=1 -f sql/enable_passage_retrieval.sql
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Frontend (Windows)

From the repository root in PowerShell, run

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

Open [PaperX](http://127.0.0.1:5173/#/workspace). If the backend is on another machine, set `PAPERX_API_URL` in `frontend/.env.local` to its address.

For Docker deployment, see the [Linux deployment guide](docs/linux-backend-windows-frontend.md).
