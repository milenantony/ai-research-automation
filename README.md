# PaperX

PaperX helps researchers discover academic papers, review evidence for research gaps, and generate cited PDF reports.

## Features

- Search arXiv and Semantic Scholar.
- Refine topics and summarize papers with Gemini.
- Retrieve PDF passages using PostgreSQL and pgvector, with abstract fallback.
- Review supporting quotes and approve or reject proposed gaps.
- Save research jobs and export reports as PDFs.

## Architecture

```mermaid
flowchart LR
    UI["React / Vite · Windows"] --> API["FastAPI · WSL Linux"]
    API <--> DB[("PostgreSQL + pgvector · WSL")]
    API <--> AI["Gemini API"]
    API <--> Papers["arXiv / Semantic Scholar"]
    API --> PDF["Source PDFs"]
```

## Run without Docker

### Linux / WSL — backend and database

Use Python 3.13, PostgreSQL with pgvector, and uv. The commands below use the existing database `paperx_demo` on port `5433`. Adjust these values for your installation.

On a fresh Ubuntu 26.04 installation, install PostgreSQL and pgvector with `sudo apt install postgresql postgresql-18-pgvector`, then start PostgreSQL with `sudo service postgresql start`. Check the port with `pg_lsclusters`. Install uv using its [installation guide](https://docs.astral.sh/uv/getting-started/installation/).

From the repository root, create the Python environment and install dependencies once.

```bash
cd backend
uv python install 3.13
uv venv --python 3.13 .venv-wsl
source .venv-wsl/bin/activate
uv pip install -r requirements.txt
```

If uv is installed at `~/.local/bin/uv` and is not on your PATH, use that full path in the commands.

Create `backend/.env` from `.env.example` if needed. Set your database password and Gemini credentials.

```env
DATABASE_URL=postgresql+psycopg://paperx:YOUR_PASSWORD@127.0.0.1:5433/paperx_demo
GEMINI_API_KEY=YOUR_GEMINI_API_KEY
GEMINI_MODEL=YOUR_AVAILABLE_MODEL
```

After creating the database and enabling the vector extension, run migrations and passage setup.

```bash
python -m alembic upgrade head
psql -h 127.0.0.1 -p 5433 -U paperx -d paperx_demo -v ON_ERROR_STOP=1 -f sql/enable_passage_retrieval.sql
```

Start the backend. In later sessions, activate the environment first.

```bash
source .venv-wsl/bin/activate
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Windows — frontend

From the repository root in PowerShell, run

```powershell
cd frontend
if (!(Test-Path .env.local)) { Copy-Item .env.example .env.local }
notepad .env.local
```

Set the API address in `.env.local`.

```env
PAPERX_API_URL=http://127.0.0.1:8000
```

Then start Vite.

```powershell
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

Open [PaperX](http://127.0.0.1:5173/#/workspace). Keep both terminals running.

## Checks

```bash
# From backend with the environment active and a test database configured
python -m pytest -q
```

```powershell
# From frontend
npm run lint
npm run build
```

For Docker deployment, see the [split deployment guide](docs/linux-backend-windows-frontend.md).
