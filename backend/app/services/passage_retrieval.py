from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Protocol
from uuid import UUID

from sqlalchemy import bindparam, select, text
from sqlalchemy.orm import Session

from app.models.research_job_papers import research_job_papers
from app.models.research_paper import ResearchPaper, research_paper_full_text


EMBEDDING_DIMENSIONS = 768


class PassageEmbedder(Protocol):
    model: str

    def embed(self, content: str, *, is_query: bool) -> Sequence[float]: ...


@dataclass(frozen=True)
class RetrievedPassage:
    job_id: UUID
    paper_id: UUID
    passage_text: str
    title: str
    source: str
    external_id: str
    paper_url: str | None
    doi: str | None
    cosine_distance: float
    page_number: int | None = None
    pdf_url: str | None = None


class PassageRetrieval:
    """Store and search page passages with fallback to selected papers' abstracts."""

    def __init__(self, db: Session, embedder: PassageEmbedder):
        self.db = db
        self.embedder = embedder

    def _selected_papers(self, job_id: UUID, paper_ids: Iterable[UUID], *, lock=False):
        selected = set(paper_ids)
        if not selected:
            return []
        statement = (
            select(ResearchPaper)
            .join(research_job_papers, research_job_papers.c.paper_id == ResearchPaper.id)
            .where(
                research_job_papers.c.job_id == job_id,
                ResearchPaper.id.in_(selected),
            )
            .order_by(ResearchPaper.id)
        )
        if lock:
            statement = statement.with_for_update(of=research_job_papers)
        papers = self.db.scalars(statement).all()
        if len(papers) != len(selected):
            raise ValueError("Every selected paper must be linked to this research job")
        return papers

    def _pdf_storage_available(self) -> bool:
        return bool(self.db.scalar(text("SELECT to_regclass('research_pdf_passages')")))

    def _vector(self, content: str, *, is_query: bool) -> str:
        return self._format_vector(self.embedder.embed(content, is_query=is_query))

    @staticmethod
    def _format_vector(vector: Sequence[float]) -> str:
        values = [float(value) for value in vector]
        if (
            len(values) != EMBEDDING_DIMENSIONS
            or not all(isfinite(value) for value in values)
            or not any(values)
        ):
            raise ValueError("Expected a finite, nonzero 768-dimensional embedding")
        return "[" + ",".join(map(str, values)) + "]"

    def ingest(self, job_id: UUID, paper_ids: Iterable[UUID]) -> int:
        """Return the number of changed passages. The caller owns the transaction."""
        papers = self._selected_papers(job_id, paper_ids, lock=True)
        if not papers:
            return 0

        scope = {"job_id": job_id, "model": self.embedder.model}
        existing = dict(self.db.execute(
            text("""
                SELECT paper_id, passage_text
                FROM research_abstract_passages
                WHERE job_id = :job_id AND embedding_model = :model
                  AND paper_id IN :paper_ids
            """).bindparams(bindparam("paper_ids", expanding=True)),
            {**scope, "paper_ids": [paper.id for paper in papers]},
        ).all())

        changed = 0
        for paper in papers:
            abstract = (paper.abstract or "").strip()
            if abstract == existing.get(paper.id, ""):
                continue

            params = {**scope, "paper_id": paper.id}
            if not abstract:
                result = self.db.execute(text("""
                    DELETE FROM research_abstract_passages
                    WHERE job_id = :job_id AND paper_id = :paper_id
                      AND embedding_model = :model
                """), params)
            else:
                result = self.db.execute(text("""
                    INSERT INTO research_abstract_passages
                        (job_id, paper_id, embedding_model, passage_text, embedding)
                    VALUES (:job_id, :paper_id, :model, :abstract, CAST(:embedding AS vector))
                    ON CONFLICT (job_id, paper_id, embedding_model) DO UPDATE
                    SET passage_text = EXCLUDED.passage_text, embedding = EXCLUDED.embedding
                    WHERE research_abstract_passages.passage_text <> EXCLUDED.passage_text
                """), {
                    **params,
                    "abstract": abstract,
                    "embedding": self._vector(abstract, is_query=False),
                })
            changed += result.rowcount
        if self._pdf_storage_available():
            saved = research_paper_full_text
            full_text = dict(self.db.execute(
                select(saved.c.paper_id, saved.c.passages)
                .join(ResearchPaper, ResearchPaper.id == saved.c.paper_id)
                .where(saved.c.paper_id.in_([paper.id for paper in papers]),
                       saved.c.pdf_url == ResearchPaper.pdf_url)
            ).all())
            changed += self._ingest_pdf_passages(scope, papers, full_text)

        return changed

    def _ingest_pdf_passages(self, scope, papers, full_text: dict) -> int:
        existing = {}
        for row in self.db.execute(text("""
            SELECT paper_id, passage_number, page_number, pdf_url, passage_text
            FROM research_pdf_passages
            WHERE job_id = :job_id AND embedding_model = :model AND paper_id IN :paper_ids
            ORDER BY passage_number
        """).bindparams(bindparam("paper_ids", expanding=True)), {
            **scope, "paper_ids": [paper.id for paper in papers],
        }):
            existing.setdefault(row.paper_id, []).append(tuple(row)[1:])

        changed = 0
        for paper in papers:
            passages = [
                (number, passage["page_number"], paper.pdf_url, passage["text"])
                for number, passage in enumerate(full_text.get(paper.id, []), start=1)
            ]
            previous = existing.get(paper.id, [])
            if passages == previous:
                continue

            params = {**scope, "paper_id": paper.id}
            if previous:
                self.db.execute(text("""
                    DELETE FROM research_pdf_passages
                    WHERE job_id = :job_id AND embedding_model = :model AND paper_id = :paper_id
                """), params)

            if passages:
                contents = [content for _, _, _, content in passages]
                embed_documents = getattr(self.embedder, "embed_documents", None)
                vectors = (
                    embed_documents(contents) if embed_documents is not None
                    else [self.embedder.embed(content, is_query=False) for content in contents]
                )
                self.db.execute(text("""
                    INSERT INTO research_pdf_passages
                        (job_id, paper_id, embedding_model, passage_number, page_number,
                         pdf_url, passage_text, embedding)
                    VALUES (:job_id, :paper_id, :model, :number, :page,
                            :url, :content, CAST(:embedding AS vector))
                """), [
                    {
                        **params, "number": number, "page": page, "url": url, "content": content,
                        "embedding": self._format_vector(vector),
                    }
                    for (number, page, url, content), vector in zip(passages, vectors, strict=True)
                ])
            changed += len(passages) or len(previous)

        return changed

    def retrieve(
        self, job_id: UUID, paper_ids: Iterable[UUID], query: str, *, limit: int = 5,
        abstracts_only: bool = False,
    ) -> list[RetrievedPassage]:
        if not query.strip():
            raise ValueError("Passage query cannot be empty")
        if limit < 1:
            raise ValueError("Passage limit must be positive")
        papers = self._selected_papers(job_id, paper_ids)
        if not papers:
            return []

        query_sql = """
                SELECT passage.job_id, passage.paper_id, passage.passage_text,
                       paper.title, paper.source, paper.external_id, paper.paper_url, paper.doi,
                       passage.embedding <=> CAST(:embedding AS vector) AS cosine_distance
                FROM research_abstract_passages AS passage
                JOIN research_papers AS paper ON paper.id = passage.paper_id
                WHERE passage.job_id = :job_id AND passage.embedding_model = :model
                  AND passage.paper_id IN :paper_ids
                ORDER BY cosine_distance, passage.paper_id
                LIMIT :limit
        """
        if not abstracts_only and self._pdf_storage_available():
            query_sql = """
                WITH pdf_hits AS (
                    SELECT indexed.*
                    FROM research_pdf_passages AS indexed
                    JOIN research_paper_full_text AS saved ON saved.paper_id = indexed.paper_id
                    JOIN research_papers AS paper ON paper.id = indexed.paper_id
                    WHERE indexed.job_id = :job_id AND indexed.embedding_model = :model
                      AND indexed.paper_id IN :paper_ids
                      AND indexed.pdf_url = saved.pdf_url AND saved.pdf_url = paper.pdf_url
                      AND saved.passages -> (indexed.passage_number - 1) ->> 'text' = indexed.passage_text
                      AND CAST(saved.passages -> (indexed.passage_number - 1) ->> 'page_number'
                               AS integer) = indexed.page_number
                ), hits AS (
                    SELECT job_id, paper_id, passage_text, embedding,
                           passage_number, page_number, pdf_url
                    FROM pdf_hits
                    UNION ALL
                    SELECT job_id, paper_id, passage_text, embedding, NULL, NULL, NULL
                    FROM research_abstract_passages AS abstract
                    WHERE job_id = :job_id AND embedding_model = :model AND paper_id IN :paper_ids
                      AND NOT EXISTS (SELECT 1 FROM pdf_hits WHERE paper_id = abstract.paper_id)
                )
                SELECT hits.job_id, hits.paper_id, hits.passage_text, hits.page_number, hits.pdf_url,
                       paper.title, paper.source, paper.external_id, paper.paper_url, paper.doi,
                       hits.embedding <=> CAST(:embedding AS vector) AS cosine_distance
                FROM hits
                JOIN research_papers AS paper ON paper.id = hits.paper_id
                ORDER BY cosine_distance, hits.paper_id, hits.passage_number
                LIMIT :limit
            """

        rows = self.db.execute(
            text(query_sql).bindparams(bindparam("paper_ids", expanding=True)),
            {
                "job_id": job_id,
                "model": self.embedder.model,
                "paper_ids": [paper.id for paper in papers],
                "embedding": self._vector(query.strip(), is_query=True),
                "limit": limit,
            },
        ).mappings()
        return [RetrievedPassage(**row) for row in rows]
