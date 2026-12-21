# ADR-005: Research workflow orchestration

## Status

Accepted and implemented.

## Decision

Use explicit Python service calls coordinated by a persisted workflow run. The runner advances through topic refinement, discovery, insight extraction, summary, gap analysis, review, and report assembly. Topic approval, paper selection, and gap review require user input.

The runner saves progress, coordinates execution with PostgreSQL advisory locks, and retries selected transient failures. A recovery loop scans active runs. Paper processing uses bounded concurrency and supports partial continuation when verified evidence remains.

## Consequences

The application owns its stage transitions and recovery behavior. The workflow is coupled to the backend process and PostgreSQL. Saved insights can be reused for the same topic. The report is assembled from saved inputs and reviewed gaps.

Earlier notes proposed AutoGen. The implemented coordinator uses direct calls. Consider a workflow framework if future branching or durable execution requirements exceed the current design.
