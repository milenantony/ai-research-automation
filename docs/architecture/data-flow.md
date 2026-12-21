# Data flow

## Guided research

```mermaid
flowchart TD
    A[Start with a topic] --> B[Refine topic]
    B --> C[Review and approve topic]
    C --> D[Discover papers]
    D --> E[Select papers]
    E --> F[Extract and save insights]
    F --> G[Generate abstract summary]
    G --> H[Analyze gaps]
    H --> I[Review gaps]
    I --> J[Compile report draft]
    J --> K[Review or print PDF]
```

The workflow pauses for topic approval and paper selection. Gap review must resolve pending proposals before report compilation proceeds. The workspace reads workflow state to show progress. Individual research endpoints also support actions outside the guided flow.

## Evidence retrieval

1. Discovery saves paper metadata and links papers to the job.
2. For selected papers, ingestion attempts to obtain supported PDFs and caches extracted text with one-based physical page numbers. Unavailable or unusable PDF text leaves the abstract available as fallback.
3. Passage ingestion embeds changed abstracts and available PDF passages with Gemini embedding model gemini-embedding-001. Vectors have 768 dimensions and are stored in pgvector tables.
4. Retrieval embeds the job topic as a query and ranks passages by cosine distance within the selected job and papers. Papers with current indexed PDF passages use those passages; other papers can use their abstracts.
5. Insight extraction checks quoted text against retrieved passages and saves verified insights for the job, paper, and topic. Source metadata and PDF page information accompany quotes when available.

The standalone extraction endpoint returns retrieved paper IDs and insights. The per-paper save endpoint persists insights and supports retry. Passage storage is provisioned by backend/sql/enable_passage_retrieval.sql.

## Reports

The summary is generated from selected paper abstracts. Gap analysis uses available saved or newly extracted insights and can fall back to abstract-based analysis when passage storage is unavailable. Reviewers approve or reject individual gaps. Report assembly includes approved gaps, references, and enabled optional sections, using saved evidence where available.

The draft is stored on the job with a revision identifier and review status. The browser prints the displayed report to PDF. Changing preferences applies to a newly generated draft.
