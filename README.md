# PaperX

PaperX is an academic research workspace for discovering papers, summarizing selected abstracts, reviewing evidence-backed research gaps, and exporting cited reports as PDFs.

![PaperX report showing a reviewed research gap, supporting quote, and references](docs/images/paperx-report.png)

## Demo

1. Open a research job such as **Solar power forecasting** and choose **Find papers**.
2. Select two papers and generate a summary. Run gap analysis on the same selection.
3. Review the proposed gap and its supporting quote, then approve it and generate the report.
4. Refresh the job to load the saved report, then choose **Save report as PDF**. The export includes the approved gap, abstract quote, and references.

The report also works when no gaps were identified or approved.

## How it works

```mermaid
flowchart LR
    UI[React workspace] --> API[FastAPI]
    API --> Search[arXiv and Semantic Scholar]
    Search --> DB[(PostgreSQL and pgvector)]
    API --> RAG[Rank selected abstracts]
    DB --> RAG
    RAG --> AI[Gemini extracts cited insights]
    AI --> Gap[Gap analysis and quote validation]
    Gap --> Review[Human gap review]
    Review --> PDF[Cited report and PDF export]
```

The retrieval unit is one paper abstract. PaperX embeds the research question and abstracts, uses cosine similarity to retrieve evidence, and verifies exact quotes before passing insights to the gap-analysis agent.


## Local setup on Windows

Install Python 3.13, Node.js 24, and PostgreSQL with the pgvector extension available. Create a PostgreSQL database and obtain a Gemini API key. Run these commands in Windows CMD from the repository root.

### Backend

```cmd
cd backend
py -3.13 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
copy .env.example .env
```

If `py` is unavailable, run the installed Python 3.13 executable with `-m venv .venv`.

Set `DATABASE_URL` and `GEMINI_API_KEY` in `backend/.env`. Set `GEMINI_MODEL` to a model available to your Gemini account. Keep credentials in the local environment file.

```cmd
set "PSYCOPG_IMPL=python"
python -m alembic upgrade head
```

Apply [the passage retrieval SQL](backend/sql/enable_passage_retrieval.sql) to the same database after migrations to enable semantic retrieval. Run it with a database role that can enable pgvector and create the passage table. For example, with a local database named `ai_research`:

```cmd
psql -h localhost -U YOUR_DB_USER -d ai_research -v ON_ERROR_STOP=1 -f sql\enable_passage_retrieval.sql
```

On Windows, PostgreSQL with pgvector can also run in WSL while the API stays on Windows. Set the host and port in `DATABASE_URL` to the address reachable from Windows. If the application role cannot enable pgvector, have the PostgreSQL administrator run `CREATE EXTENSION vector` in the application database first, then apply the SQL script as the application role.

Start the API and leave the terminal running.

```cmd
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Frontend

In a second CMD window, from the repository root:

```cmd
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

Open [the local workspace](http://127.0.0.1:5173/#/workspace) and sign in.

## Verification

For backend tests, create `backend/.env.test` with a `DATABASE_URL` for a dedicated test database. From `backend`, with the virtual environment active, run `python -m pytest -q`. To run the optional pgvector integration test, provision passage storage in the test database and set `PAPERX_TEST_PGVECTOR=1`.

From `frontend`, use `npm run lint` and `npm run build`. GitHub Actions checks pgvector retrieval, report reload, and browser PDF output.

See the [system architecture](docs/architecture/system-architecture.md) for the design and workflow.
