from collections import Counter
from contextlib import nullcontext
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.api.routes import research, workflow
from app.models import ResearchPaper, ResearchPaperInsights
from app.schemas.research import GapAnalysisResponse
from app.services import workflow_runner
from app.services.paper_service import PaperService


def test_refined_job_resumes_failed_paper_then_reviews_the_draft(client, db_session, monkeypatch):
    job = client.post("/research-jobs", json={
        "topic": "How do solar forecast models compare?",
        "search_terms": "solar irradiance forecast",
        "research_scope": "Compare models benchmarked on ground-station data.",
    })
    assert job.status_code == 201, job.text
    assert job.json()["research_scope"].startswith("Compare models")
    job_id = UUID(job.json()["id"])
    papers = [
        ResearchPaper(source="arxiv", external_id=str(uuid4()), title=title, abstract="Observed forecasts.")
        for title in ("Solar Study", "Satellite Study")
    ]
    db_session.add_all(papers)
    db_session.flush()
    PaperService.link_papers_to_job(db_session, job_id, papers)
    paper_ids = [str(paper.id) for paper in papers]
    db_session.add_all([
        ResearchPaperInsights(
            job_id=job_id, paper_id=paper.id, topic=job.json()["topic"], generated_at=datetime.now(timezone.utc),
            insights=[{
                "paper_id": str(paper.id), "source": paper.source, "title": paper.title,
                "external_id": paper.external_id, "paper_url": None, "doi": None, "category": "methodology",
                "claim": "The paper measures forecast error.", "evidence_quote": "Observed forecasts.",
                "page_number": 7, "pdf_url": "https://example.org/study.pdf",
            }],
        ) for paper in papers
    ])
    db_session.commit()

    attempts = Counter()

    def process_paper(active_job, paper_id):
        assert active_job == job_id
        attempts[paper_id] += 1
        if str(paper_id) == paper_ids[1] and attempts[paper_id] == 1:
            raise HTTPException(502, "Paper extraction encountered a temporary error.")
        return 1

    monkeypatch.setattr(workflow, "run_workflow", workflow_runner._run_workflow)
    monkeypatch.setattr(workflow_runner, "SessionLocal", lambda: nullcontext(db_session))
    monkeypatch.setattr(workflow_runner, "_process_paper", process_paper)
    monkeypatch.setattr(research, "_generate_summary", lambda job, context: research.ResearchSummaryResponse(
        job_id=job.id, topic=job.topic, summary="Summary text.",
    ))
    run_gap = AsyncMock(return_value=GapAnalysisResponse(
        job_id=job_id, topic=job.json()["topic"], gaps=[{
            "category": "inferred_gap",
            "description": "Evaluate additional stations.",
            "supporting_paper_ids": [paper_ids[0]],
            "evidence": "The selected study describes measured forecasts.",
        }],
    ))
    monkeypatch.setattr(research, "GapAnalysisAgent", Mock(return_value=Mock(run=run_gap)))

    root = f"/research-jobs/{job_id}"
    started = client.post(f"{root}/workflow", json={"paper_ids": paper_ids})
    assert started.status_code == 202, started.text
    failed = client.get(f"{root}/workflow").json()
    assert failed["status"] == "failed"
    assert [task["status"] for task in failed["paper_tasks"]] == ["completed", "failed"]
    assert client.get(f"{root}/summaries").json() == []

    assert client.post(f"{root}/workflow:resume").status_code == 202
    paused = client.get(f"{root}/workflow").json()
    assert (paused["status"], paused["stage"]) == ("paused", "review_gaps")
    assert [task["attempts"] for task in paused["paper_tasks"]] == [1, 2]
    [summary] = client.get(f"{root}/summaries").json()
    [gaps] = client.get(f"{root}/gap-analyses").json()
    assert client.get(f"{root}/reports/latest").json() == {"report": None}

    assert client.post(f"{root}/workflow:resume").status_code == 202
    assert client.get(f"{root}/workflow").json()["status"] == "paused"
    decision = client.patch(f"{root}/gap-analyses/{gaps['id']}/review", json={
        "gap_index": 0, "review_status": "approved",
    })
    assert decision.status_code == 200, decision.text
    assert client.post(f"{root}/workflow:resume").status_code == 202
    assert client.get(f"{root}/workflow").json()["status"] == "completed"
    assert len(client.get(f"{root}/summaries").json()) == 1
    run_gap.assert_awaited_once()
    report = client.get(f"{root}/reports/latest").json()["report"]
    assert "## Methods comparison" in report
    assert "https://example.org/study.pdf#page=7" in report
    assert "Evaluate additional stations." in report
    assert sum(attempts.values()) == 3

    review = f"{root}/reports/review"
    first = client.get(review).json()
    assert first["status"] == "pending_review"
    missing_note = client.patch(review, json={
        "revision": first["revision"], "decision": "revision_requested",
    })
    assert missing_note.status_code == 422
    requested = client.patch(review, json={
        "revision": first["revision"], "decision": "revision_requested", "note": "Clarify the evidence.",
    })
    assert requested.status_code == 200, requested.text
    assert requested.json()["status"] == "revision_requested"

    draft = client.post(f"{root}/reports:generate", json={"summary_id": summary["id"], "gap_analysis_id": gaps["id"]})
    assert draft.status_code == 200, draft.text
    second = client.get(review).json()
    assert second["revision"] != first["revision"]
    assert second["status"] == "pending_review"
    assert second["note"] == "Clarify the evidence."
    stale = client.patch(review, json={"revision": first["revision"], "decision": "approved"})
    assert stale.status_code == 409
    approved = client.patch(review, json={"revision": second["revision"], "decision": "approved"})
    assert approved.status_code == 200, approved.text
    assert client.get(review).json()["status"] == "approved"
