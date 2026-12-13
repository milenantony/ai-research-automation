# PaperX

PaperX helps you find academic papers, summarize their abstracts, and identify questions for further research. You can review suggested research gaps against quotes from the papers, then export a report with citations as a PDF.

## Features

- **Research workspace** — Sign in to create and revisit saved research jobs.
- **Guided and manual research** — Refine a topic with Gemini, edit suggested search terms, and run individual steps or follow a guided workflow. Retry unfinished papers or continue with verified results.
- **Paper discovery** — Search arXiv and Semantic Scholar and select which papers to save and analyze.
- **Source retrieval** — Extract page-numbered passages from text-based PDFs and rank relevant passages with pgvector when enabled. Use abstracts when PDF text is unavailable.
- **Summaries and insights** — Summarize selected papers' abstracts and extract structured insights from saved papers.
- **Evidence review** — Review proposed research gaps, check verified quotes against the source, and approve or reject each gap. PDF evidence links to the cited page.
- **Report generation and export** — Configure optional sections, generate a cited draft, approve it or request revisions, and save it as a PDF through the browser.

## How the project is organized

- **Frontend (React)** is the workspace where you search for papers, review suggested gaps, and export reports.
- **Backend (FastAPI)** searches arXiv and Semantic Scholar, extracts text from supported PDFs, and uses Gemini to summarize abstracts and suggest research gaps. It checks supporting quotes against the source text.
- **Database (PostgreSQL with pgvector)** saves your research jobs, papers, and reports. It also helps the backend find relevant passages. The backend uses a paper's abstract when PDF text is unavailable.

```mermaid
flowchart LR
    Researcher["Researcher"] --> UI["React workspace"]
    UI -->|Browser print| Export["Report PDF"]
    UI <-->|HTTP API| API

    subgraph Backend["FastAPI backend"]
        API["Account, research, and workflow routes"]
        Workflow["Guided workflow and research services"]
        Discovery["Paper discovery"]
        Evidence["PDF ingestion, passage retrieval, and quote verification"]
        Reports["Summary, gap analysis, and report generation"]

        API --> Workflow
        Workflow --> Discovery
        Workflow --> Evidence
        Workflow --> Reports
        Evidence -->|Source passages and abstracts| Reports
    end

    Discovery -->|Search| Sources["arXiv and Semantic Scholar"]
    Evidence -->|Fetch full text| PDF["Source PDFs"]
    Workflow -->|Topic refinement and insights| Gemini["Gemini API"]
    Reports -->|Summaries and gap suggestions| Gemini
    Evidence -->|Passage embeddings| Gemini
    API <-->|Accounts and jobs| DB[("PostgreSQL with optional pgvector")]
    Workflow <-->|Workflow state and research results| DB
    Evidence <-->|PDF text and passage vectors| DB
```

See the [system architecture](docs/architecture/system-architecture.md) for more detail.

## Run locally on Windows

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

Apply [the passage retrieval SQL](backend/sql/enable_passage_retrieval.sql) to the same database after migrations to enable semantic retrieval. Run it with a database role that can enable pgvector and create the passage tables. This example uses a local database named `ai_research`.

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

Run these commands in a second CMD window from the repository root.

```cmd
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

Open [the local workspace](http://127.0.0.1:5173/#/workspace) and sign in.

<details>
<summary>Try the demo</summary>

![PaperX report showing a reviewed research gap, supporting quote, and references](docs/images/paperx-report.png)

This example uses a text-based PDF available from arXiv. [Attention Is All You Need (arXiv:1706.03762)](https://arxiv.org/abs/1706.03762)

1. Create a research job titled **Attention Is All You Need** and choose **Find papers**. Select the arXiv result with that title.
2. Choose **Check PDF** on the saved paper and wait for **Full text ready**. Run **Generate summary** and **Analyze research gaps** with that paper selected. Gap analysis uses the saved PDF passages, and the summary uses the abstract.
3. Review a proposed gap with a **PDF page** citation. Open the link and check the quote on the cited page before choosing **Approve**. Gap wording and the cited page can vary between Gemini runs.
4. Choose **Generate report**. Reload the job and confirm the saved report still shows the approved gap and its page link. Choose **Save report as PDF**, then select **Save as PDF** in the browser print dialog. The exported PDF includes the quote and a clickable link to the cited page.

If the discovery providers are unavailable, copy the job UUID from the browser address and run this command from `backend` using the same `DATABASE_URL` as the API. Then reload the job and continue at step 2.

```cmd
python -m scripts.seed_pdf_demo YOUR_JOB_UUID
```

If the PDF has no usable text, PaperX shows **PDF text unavailable** and uses the abstract when available. Choose **Retry PDF** to check the source again. PaperX reuses saved passages while the source URL stays the same. Choose **Refresh PDF** when a publisher has replaced the document at the same URL. Reports can also be generated when no gaps were identified or approved.

</details>

<details>
<summary>Run the checks</summary>

For backend tests, create `backend/.env.test` with a `DATABASE_URL` for a dedicated test database. From `backend`, with the virtual environment active, run `python -m pytest -q`. To run the optional pgvector integration test, provision passage storage in the test database and set `PAPERX_TEST_PGVECTOR=1`.

To reproduce PDF ingestion, fallback, and retry with controlled inputs, run `python -m pytest -q tests/test_pdf_ingestion.py` from `backend`. With pgvector enabled, `python -m pytest -q tests/test_passage_retrieval.py tests/test_insight_extraction.py` checks ranking, exact quote verification, and saved report citations.

From `frontend`, use `npm run lint` and `npm run build`. The [passage retrieval workflow](.github/workflows/passage-retrieval.yml) generates a test report and verifies that its exact page link survives reload and PDF export.

</details>
