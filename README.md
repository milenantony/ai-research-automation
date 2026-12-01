# PaperX

PaperX is an academic research workspace for discovering papers, summarizing selected abstracts, reviewing evidence-backed research gaps, and exporting cited reports as PDFs.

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

## Demo walkthrough

1. Create a research job such as **Solar irradiance forecasting** and search for papers.
2. Select papers with abstracts and generate a summary.
3. Optionally analyze gaps and approve any proposals to include.
4. Generate the report, refresh the job page to confirm it reloads, and use **Save report as PDF** to open the browser print dialog.

A saved summary can produce a report even when no gap analysis exists or no gaps were approved. Paper discovery can use arXiv when Semantic Scholar is unavailable.

## Verification

For backend tests, create `backend/.env.test` with a `DATABASE_URL` for a dedicated test database. From `backend`, with the virtual environment active, run `python -m pytest -q`. To run the optional pgvector integration test, provision passage storage in the test database and set `PAPERX_TEST_PGVECTOR=1`.

From `frontend`, use `npm run lint` and `npm run build`. GitHub Actions checks pgvector retrieval, report reload, and browser PDF output.

See the [system architecture](docs/architecture/system-architecture.md) for the design and workflow.
