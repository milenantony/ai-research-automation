# Data models and interfaces

## Stored records

| Record | Purpose |
| --- | --- |
| accounts, account_sessions | Accounts and session records |
| research_jobs | Topic, owner, search terms, scope, status, report draft, review state, and section preferences |
| research_papers | Source identifiers, title, authors, abstract, dates, and source links |
| research_job_papers | Many-to-many job and paper links |
| research_paper_full_text | Cached PDF passages and their source URL |
| research_paper_insights | Verified insights keyed by job and paper, with the associated topic |
| research_summaries, research_summary_papers | Saved summaries and ordered source papers |
| research_gap_analyses | Proposed gaps, selected sources, and review decisions |
| research_workflow_runs | Stage, status, paper tasks, retry state, and output identifiers |
| research_abstract_passages, research_pdf_passages | Optional SQL-provisioned vector records scoped to job, paper, and model |

Models are defined in backend/app/models. API schemas are in backend/app/schemas/research.py and route modules. The report draft is stored on the job; it has no separate report table.

## API entry points

Paths below are relative to /research-jobs unless otherwise indicated. Use /docs on the running backend for complete schemas.

| Method and path | Purpose |
| --- | --- |
| POST /workflow:start | Create a job and queue topic refinement |
| POST /{job_id}/workflow:approve-topic | Approve the topic and start discovery |
| POST /{job_id}/workflow | Start analysis with linked paper_ids |
| GET /{job_id}/workflow | Read current workflow state |
| POST /{job_id}/workflow:resume | Resume eligible saved work |
| POST /{job_id}/workflow:continue-partial | Continue with eligible completed evidence |
| POST / and GET / | Create or list jobs |
| GET, PUT, DELETE /{job_id} | Read, update, or delete a job |
| POST /refine-topic | Request topic suggestions |
| POST /{job_id}/papers:search | Discover and link papers |
| GET /{job_id}/papers | List linked papers |
| POST /{job_id}/papers/{paper_id}/pdf:retry | Retry PDF ingestion |
| POST /{job_id}/papers:extract-insights | Extract insights from retrieved passages |
| GET, POST /{job_id}/papers/{paper_id}/insights | Read or save paper insights |
| POST /{job_id}/papers/{paper_id}/insights:retry | Regenerate saved insights |
| POST /{job_id}/papers:generate-summary | Generate a summary from linked papers |
| GET /{job_id}/summaries | List saved summaries |
| POST /{job_id}/papers:analyze-gaps | Propose gaps from selected papers |
| GET /{job_id}/gap-analyses | List saved analyses |
| PATCH /{job_id}/gap-analyses/{analysis_id}/review | Review a gap by index |
| PATCH /{job_id}/report-preferences | Save optional section choices |
| POST /{job_id}/reports:generate | Assemble a draft from saved inputs |
| GET /{job_id}/reports/latest | Read the latest report |
| GET, PATCH /{job_id}/reports/review | Read or record a revision-specific review |

Account endpoints are under /auth with register and session operations. GET /healthz checks database connectivity.
