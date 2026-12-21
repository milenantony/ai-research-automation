# System overview

## Purpose

PaperX supports academic literature exploration. Researchers can refine a question, discover papers, select sources, inspect quoted evidence, review proposed research gaps, and save a report as a PDF through the browser print dialog.

## User experience

The React workspace provides account access and a personal library of research jobs. A guided workflow pauses for topic approval, paper selection, and gap review. Researchers can also work with saved papers, insights, summaries, and reports through individual actions.

Report preferences control optional literature review, methods comparison, and research gaps sections in the next draft. The summary and references remain included. Report review records approval or a revision request against a draft revision.

## Scope

Discovery uses arXiv and Semantic Scholar. Gemini supplies text generation and embeddings. Available PDF text provides page-level evidence; abstracts are used when PDF text is unavailable. The summary uses selected abstracts. Verified quotes and reviewed gaps provide additional evidence for the report.

A proposed gap reflects the sources examined. Researchers should assess its relevance and check the wider literature. Quote matching establishes that a quotation occurs in the supplied source and does not establish that every interpretation is correct.

## Runtime

The frontend is a React and Vite application. The FastAPI backend uses SQLAlchemy and PostgreSQL. pgvector supports passage similarity search. The backend contains the workflow coordinator and research services in one application.
