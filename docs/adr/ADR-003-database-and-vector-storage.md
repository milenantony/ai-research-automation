# ADR-003: Database and vector storage

## Status

Accepted and implemented.

## Context

PaperX needs relational storage for jobs and research results alongside similarity search over source passages.

## Decision

Use PostgreSQL for application records and pgvector for passage embeddings. The application stores abstract and PDF vectors in separate tables provisioned by backend/sql/enable_passage_retrieval.sql. Records include the job, paper, and embedding model. PDF records also include passage and page numbers.

## Consequences

A single database service supports application state and retrieval. The application must provision the vector extension and keep indexed passages aligned with their source text. Retrieval uses cosine distance and falls back to abstracts for papers without current PDF passages. Larger collections may require measured index and query improvements.

## Review conditions

Revisit the decision if measured retrieval latency, dataset size, or independent scaling requirements justify another storage service.
