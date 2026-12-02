# PaperX

PaperX is an academic research workspace for discovering papers, summarizing selected abstracts, reviewing evidence-backed research gaps, and exporting cited reports as PDFs.

![PaperX report showing a reviewed research gap, supporting quote, and references](docs/images/paperx-report.png)

## Demo

This example uses a text-based PDF available from arXiv. [Attention Is All You Need (arXiv:1706.03762)](https://arxiv.org/abs/1706.03762)

1. After local setup, create a research job titled **Attention Is All You Need** and choose **Find papers**. Select the arXiv result with that title.
2. Choose **Check PDF** on the saved paper and wait for **Full text ready**. Run **Generate summary** and **Analyze research gaps** with that paper selected. Gap analysis uses the saved PDF passages, and the summary uses the abstract.
3. Review a proposed gap with a **PDF page** citation. Open the link and check the quote on the cited page before choosing **Approve**. Gap wording and the cited page can vary between Gemini runs.
4. Choose **Generate report**. Reload the job and confirm the saved report still shows the approved gap and its page link. Choose **Save report as PDF**, then select **Save as PDF** in the browser print dialog. The exported PDF includes the quote and a clickable link to the cited page.

If the discovery providers are unavailable, copy the job UUID from the browser address and run this command from `backend` using the same `DATABASE_URL` as the API. Then reload the job and continue at step 2.

```cmd
python -m scripts.seed_pdf_demo YOUR_JOB_UUID
```

If the PDF has no usable text, PaperX shows **PDF text unavailable** and uses the abstract when available. Choose **Retry PDF** to check the source again. PaperX reuses saved passages while the source URL stays the same. Choose **Refresh PDF** when a publisher has replaced the document at the same URL. Reports can also be generated when no gaps were identified or approved.

## How it works

```mermaid
flowchart LR
    UI[React workspace] --> API[FastAPI]
    API --> Search[arXiv and Semantic Scholar]
    Search --> DB[(PostgreSQL and pgvector)]
    API --> Ingest[Download PDFs and extract page passages]
    Ingest --> DB
    API --> RAG[Rank PDF passages or abstracts]
    DB --> RAG
    RAG --> AI[Gemini extracts cited insights]
    AI --> Gap[Gap analysis and quote validation]
    Gap --> Review[Human gap review]
    Review --> PDF[Cited report and PDF export]
```

PaperX splits extracted PDF text into overlapping passages within each physical page. It ranks the selected papers' passages with Gemini embeddings and pgvector cosine similarity, using a paper's abstract when its PDF text is unavailable. It verifies quotes against the retrieved passage before passing evidence to the gap-analysis agent. Downloads support arXiv, ACL Anthology, and OpenReview.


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

Apply [the passage retrieval SQL](backend/sql/enable_passage_retrieval.sql) to the same database after migrations to enable semantic retrieval. Run it with a database role that can enable pgvector and create the passage tables. For example, with a local database named `ai_research`:

```cmd
psql -h localhost -U YOUR_DB_USER -d ai_research -v ON_ERROR_STOP=1 -f sql\enable_passage_retrieval.sql
```

If abstract retrieval was already enabled, rerun the same SQL after updating PaperX to enable PDF passage retrieval.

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

To reproduce PDF ingestion, fallback, and retry with controlled inputs, run `python -m pytest -q tests/test_pdf_ingestion.py` from `backend`. With pgvector enabled, `python -m pytest -q tests/test_passage_retrieval.py tests/test_insight_extraction.py` checks ranking, exact quote verification, and saved report citations.

From `frontend`, use `npm run lint` and `npm run build`. The [passage retrieval workflow](.github/workflows/passage-retrieval.yml) generates a test report and verifies that its exact page link survives reload and PDF export.

See the [system architecture](docs/architecture/system-architecture.md) for the design and workflow.
