import logging
from dataclasses import asdict
from time import monotonic
from urllib.parse import urljoin
from typing import Literal
from uuid import UUID

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.research_paper import ResearchPaper, research_paper_full_text
from app.services.pdf_passages import MAX_PDF_BYTES, build_paper_passages


logger = logging.getLogger(__name__)
PDF_HOSTS = {"arxiv.org", "export.arxiv.org", "aclanthology.org", "openreview.net"}
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
DOWNLOAD_SECONDS = 10


PdfIngestionStatus = Literal["not_checked", "ready", "unavailable", "no_pdf"]


def pdf_ingestion_statuses(
    db: Session, papers: list[ResearchPaper]
) -> dict[UUID, PdfIngestionStatus]:
    saved = research_paper_full_text
    paper_ids = [paper.id for paper in papers if paper.pdf_url]
    cached = dict(db.execute(
        select(saved.c.paper_id, func.json_array_length(saved.c.passages))
        .join(ResearchPaper, ResearchPaper.id == saved.c.paper_id)
        .where(saved.c.paper_id.in_(paper_ids), saved.c.pdf_url == ResearchPaper.pdf_url)
    ).all()) if paper_ids else {}
    statuses = {}
    for paper in papers:
        if not paper.pdf_url:
            statuses[paper.id] = "no_pdf"
        elif paper.id not in cached:
            statuses[paper.id] = "not_checked"
        else:
            statuses[paper.id] = "ready" if cached[paper.id] else "unavailable"
    return statuses


def download_pdf(client: httpx.Client, pdf_url: str) -> bytes | None:
    deadline = monotonic() + DOWNLOAD_SECONDS
    try:
        url = httpx.URL(pdf_url)
        if url.scheme == "http" and url.host in {"arxiv.org", "export.arxiv.org"}:
            if url.port not in (None, 80):
                return None
            url = url.copy_with(scheme="https", port=None)

        for _ in range(4):
            if (
                url.scheme != "https" or url.host not in PDF_HOSTS
                or url.port not in (None, 443) or url.userinfo
                or monotonic() >= deadline
            ):
                return None

            with client.stream(
                "GET", url, follow_redirects=False, headers={"Accept-Encoding": "identity"},
            ) as response:
                if response.status_code in REDIRECT_STATUSES and "location" in response.headers:
                    url = httpx.URL(urljoin(str(url), response.headers["location"]))
                    continue
                if (
                    response.status_code != 200
                    or response.headers.get("content-encoding", "identity").lower() != "identity"
                ):
                    return None

                body = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    if len(body) + len(chunk) > MAX_PDF_BYTES or monotonic() >= deadline:
                        return None
                    body.extend(chunk)
                return bytes(body) if b"%PDF-" in body[:1024] else None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return None

    return None


def ingest_selected_pdfs(
    db: Session, papers: list[ResearchPaper], *, force: bool = False
) -> dict[UUID, PdfIngestionStatus]:
    """Check selected PDFs and record text or fallback. The caller owns the transaction."""
    statuses = pdf_ingestion_statuses(db, papers)
    candidates = [
        paper.id for paper in papers
        if statuses[paper.id] == "not_checked" or (force and paper.pdf_url)
    ]
    if not candidates:
        return statuses

    # Serialize downloads for each paper across jobs and recheck after obtaining the lock.
    locked_papers = list(db.scalars(
        select(ResearchPaper).where(ResearchPaper.id.in_(candidates))
        .order_by(ResearchPaper.id).with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    ))
    statuses.update(pdf_ingestion_statuses(db, locked_papers))
    with httpx.Client(timeout=5.0, trust_env=False) as client:
        for paper in locked_papers:
            if not paper.pdf_url or (not force and statuses[paper.id] != "not_checked"):
                continue

            passages = build_paper_passages(download_pdf(client, paper.pdf_url), None)
            if not passages:
                logger.info("No usable PDF text for paper %s", paper.id)
            statement = insert(research_paper_full_text).values(
                paper_id=paper.id, pdf_url=paper.pdf_url, passages=[asdict(p) for p in passages]
            )
            db.execute(statement.on_conflict_do_update(
                index_elements=[research_paper_full_text.c.paper_id],
                set_={"pdf_url": statement.excluded.pdf_url, "passages": statement.excluded.passages},
            ))
            statuses[paper.id] = "ready" if passages else "unavailable"
    return statuses
