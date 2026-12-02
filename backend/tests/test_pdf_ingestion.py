import httpx

from app.services import pdf_ingestion


def test_download_upgrades_legacy_arxiv_and_validates_redirects():
    requests = []

    def respond(request):
        requests.append(str(request.url))
        if request.url.host == "export.arxiv.org":
            return httpx.Response(302, headers={"Location": "https://arxiv.org/pdf/paper"})
        return httpx.Response(200, content=b"%PDF-1.7 test")

    with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True) as client:
        assert pdf_ingestion.download_pdf(client, "http://export.arxiv.org/pdf/paper") == b"%PDF-1.7 test"
    assert requests == ["https://export.arxiv.org/pdf/paper", "https://arxiv.org/pdf/paper"]


def test_download_does_not_follow_redirects_outside_repository_hosts():
    requests = []

    def respond(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://example.com/paper.pdf"})

    with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True) as client:
        assert pdf_ingestion.download_pdf(client, "https://arxiv.org/pdf/paper") is None
    assert requests == ["https://arxiv.org/pdf/paper"]


def test_download_rejects_oversized_and_non_pdf_responses(monkeypatch):
    monkeypatch.setattr(pdf_ingestion, "MAX_PDF_BYTES", 10)
    for body in (b"%PDF-1.7 oversized", b"<html>"):
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
        with httpx.Client(transport=transport) as client:
            assert pdf_ingestion.download_pdf(client, "https://arxiv.org/pdf/paper") is None


def test_ingestion_status_reuses_cached_result_and_refreshes_on_retry(client, db_session, monkeypatch):
    from types import SimpleNamespace
    from uuid import UUID

    from sqlalchemy import select

    from app.models.research_paper import ResearchPaper, research_paper_full_text
    from app.services.paper_service import PaperService
    from app.services.pdf_passages import PaperPassage

    job_id = UUID(client.post("/research-jobs", json={"topic": "PDF test"}).json()["id"])
    paper = ResearchPaper(
        external_id="day5-ingestion-test", source="arxiv", title="Paper", authors=[],
        abstract="Abstract fallback", pdf_url="https://arxiv.org/pdf/day5-test",
    )
    db_session.add(paper)
    db_session.flush()
    PaperService.link_papers_to_job(db_session, job_id, [paper])
    base = f"/research-jobs/{job_id}/papers"
    retry = f"{base}/{paper.id}/pdf:retry"

    calls = []
    outcomes = iter([None, b"pdf", b"pdf"])

    def download(client, url):
        calls.append(url)
        return next(outcomes)

    monkeypatch.setattr(pdf_ingestion, "download_pdf", download)
    monkeypatch.setattr(
        pdf_ingestion, "build_paper_passages",
        lambda pdf, abstract: [PaperPassage("Evidence", 3)] if pdf else [],
    )

    assert client.get(base).json()[0]["pdf_ingestion_status"] == "not_checked"
    assert pdf_ingestion.ingest_selected_pdfs(db_session, [paper]) == {paper.id: "unavailable"}
    assert client.get(base).json()[0]["pdf_ingestion_status"] == "unavailable"
    assert pdf_ingestion.ingest_selected_pdfs(db_session, [paper]) == {paper.id: "unavailable"}
    assert len(calls) == 1

    response = client.post(retry)
    assert response.status_code == 200, response.text
    assert response.json()["pdf_ingestion_status"] == "ready"
    assert client.get(base).json()[0]["pdf_ingestion_status"] == "ready"
    assert pdf_ingestion.ingest_selected_pdfs(db_session, [paper]) == {paper.id: "ready"}
    assert len(calls) == 2

    fields = ("external_id", "source", "title", "abstract", "authors", "published_date", "paper_url", "doi")
    rediscovered = SimpleNamespace(**{field: getattr(paper, field) for field in fields})
    rediscovered.pdf_url = "https://arxiv.org/pdf/day5-new-version"
    PaperService.save_papers(db_session, [rediscovered])
    assert paper.pdf_url == rediscovered.pdf_url
    assert client.get(base).json()[0]["pdf_ingestion_status"] == "not_checked"
    assert pdf_ingestion.ingest_selected_pdfs(db_session, [paper]) == {paper.id: "ready"}
    assert len(calls) == 3
    saved = db_session.execute(select(research_paper_full_text).where(
        research_paper_full_text.c.paper_id == paper.id
    )).one()
    assert saved.pdf_url == paper.pdf_url
    assert saved.passages == [{"text": "Evidence", "page_number": 3}]

    other = client.post("/research-jobs", json={"topic": "Other job"}).json()["id"]
    assert client.post(f"/research-jobs/{other}/papers/{paper.id}/pdf:retry").status_code == 404
    assert len(calls) == 3
