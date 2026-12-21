# System architecture

## Components

| Component | Responsibility |
| --- | --- |
| React and Vite | Workspace, guided reviews, saved reports, and browser PDF printing |
| FastAPI | Account and research endpoints, request validation, and workflow entry points |
| Workflow runner | Executes saved stages, pauses for user decisions, and resumes eligible work |
| Research services | Topic refinement, discovery, insight extraction, gap analysis, and report assembly |
| PostgreSQL | Jobs, papers, associations, saved evidence, workflow state, and report drafts |
| pgvector | Embeddings and cosine-distance passage retrieval |
| Gemini | Text generation and 768-dimensional retrieval embeddings |
| arXiv and Semantic Scholar | Paper discovery and source metadata |

## Application boundaries

The backend is a modular monolith. Routes live in backend/app/api/routes, application services in backend/app/services, persistence models in backend/app/models, and API schemas in backend/app/schemas. Provider adapters are under services/providers and services/paper_retrieval. Topic refinement and paper search query generation use Agent Framework with a Gemini chat client.

The frontend calls the backend through relative paths. Vite proxies research and account requests during development. The full Docker image serves the built frontend from FastAPI when PAPERX_FRONTEND_DIST is set. The backend-only image can run alongside a separate frontend.

## Workflow execution

The workflow runner uses explicit Python calls and a persisted research_workflow_runs record. FastAPI background tasks launch work after a request, and a recovery loop scans for queued or running work. PostgreSQL advisory locks coordinate execution. Paper processing uses up to three threads per run.

Transient failures can be retried with bounded delays. A failed run can be resumed from its saved stage. Partial continuation is available after paper processing finishes with failures and at least one completed paper has verified insights. Omitted papers are identified in the resulting report.

## Storage and retrieval

Paper metadata is shared across jobs and identified by source and external ID. Job associations define the selected research context. Extracted PDF passages are cached per paper and URL. Vector records are scoped by job, paper, and embedding model. See [Data flow](data-flow.md) for fallback behavior.

## Deployment

The repository includes a backend-only Docker Compose setup for Linux and a full application Dockerfile for hosted deployment. The hosted startup script applies Alembic migrations, runs the pgvector SQL setup, and starts Uvicorn. PostgreSQL must support the vector extension.
