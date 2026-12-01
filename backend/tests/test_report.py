from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.models.research_gap_analysis import ResearchGapAnalysis
from app.models.research_paper import ResearchPaper
from app.models.research_summary import ResearchSummary
from app.services.paper_retrieval.arxiv import ArxivClient
from app.services.paper_retrieval.semantic_scholar import SemanticScholarClient
from app.services.paper_service import PaperService
from app.services.summary_service import save_linked_paper_summary


def test_report_uses_only_approved_gaps_and_cites_sources(
    client, db_session, monkeypatch
):
    job = client.post(
        "/research-jobs", json={"topic": "Solar forecasting"}
    ).json()
    job_id = UUID(job["id"])
    job_path = f"/research-jobs/{job_id}"
    latest_path = f"{job_path}/reports/latest"
    search_path = f"{job_path}/papers:search"

    assert job["status"] == "PENDING"
    latest = client.get(latest_path)
    assert latest.status_code == 200, latest.text
    assert latest.json() == {"report": None}
    assert client.get(f"/research-jobs/{uuid4()}/reports/latest").status_code == 404

    monkeypatch.setattr(ArxivClient, "search", AsyncMock(return_value=[]))
    monkeypatch.setattr(SemanticScholarClient, "search", AsyncMock(return_value=[]))
    search = client.post(search_path, json={"max_results": 1})
    assert search.status_code == 200, search.text
    assert client.get(job_path).json()["status"] == "RUNNING"

    paper = ResearchPaper(
        source="arxiv",
        external_id="report-paper-1",
        title="Solar forecasting study",
        abstract="The evaluation period was short.",
        authors=[],
        doi="10.1234/example",
    )
    db_session.add(paper)
    db_session.flush()
    PaperService.link_papers_to_job(db_session, job_id, [paper])
    save_linked_paper_summary(
        db_session, job_id, "Summary of the study.", [paper.id]
    )
    analysis = ResearchGapAnalysis(
        job_id=job_id,
        topic=job["topic"],
        selected_paper_ids=[str(paper.id)],
        gaps=[
            {
                "category": "author_reported_limitation",
                "description": "Short evaluation period.",
                "supporting_paper_ids": [str(paper.id)],
                "evidence": "The abstract reports a short evaluation period.",
                "review_status": "approved",
            },
            {
                "category": "inferred_gap",
                "description": "Unreviewed proposal.",
                "supporting_paper_ids": [str(paper.id)],
                "evidence": "A tentative inference.",
                "review_status": "rejected",
            },
        ],
    )
    db_session.add(analysis)
    db_session.commit()

    summary_id = db_session.scalars(
        select(ResearchSummary.id).where(ResearchSummary.job_id == job_id)
    ).one()
    request = {
        "summary_id": str(summary_id),
        "gap_analysis_id": str(analysis.id),
    }
    response = client.post(
        f"/research-jobs/{job_id}/reports:generate", json=request
    )

    assert response.status_code == 200, response.text
    report = response.json()["report"]
    assert "Summary of the study." in report
    assert "Short evaluation period." in report
    assert "Unreviewed proposal." not in report
    assert "Solar forecasting study" in report
    assert "DOI: 10.1234/example" in report
    assert "[1]" in report
    assert client.get(job_path).json()["status"] == "COMPLETED"
    latest = client.get(latest_path)
    assert latest.status_code == 200, latest.text
    assert latest.json() == {"report": report}

    repeat_search = client.post(search_path, json={"max_results": 1})
    assert repeat_search.status_code == 200, repeat_search.text
    assert client.get(job_path).json()["status"] == "COMPLETED"
    assert client.get(latest_path).json() == {"report": report}

    analysis.gaps = [
        {**analysis.gaps[0], "review_status": "pending"},
        analysis.gaps[1],
    ]
    db_session.commit()
    no_approval = client.post(
        f"/research-jobs/{job_id}/reports:generate", json=request
    )
    assert no_approval.status_code == 200, no_approval.text
    summary_report = no_approval.json()["report"]
    assert "Summary of the study." in summary_report
    assert "No gaps were approved." in summary_report
    assert "Short evaluation period." not in summary_report
    assert "Unreviewed proposal." not in summary_report
    assert "Reviewed research gaps" not in summary_report
    assert client.get(latest_path).json() == {"report": summary_report}
    other_job = client.post(
        "/research-jobs", json={"topic": "Wind forecasting"}
    ).json()
    wrong_job = client.post(
        f"/research-jobs/{other_job['id']}/reports:generate",
        json=request,
    )
    assert wrong_job.status_code == 404

@pytest.mark.parametrize("with_empty_analysis", [False, True])
def test_report_can_be_generated_without_gaps(client, db_session, with_empty_analysis):
    job = client.post("/research-jobs", json={"topic": "Solar forecasting"}).json()
    job_id = UUID(job["id"])
    job_path = f"/research-jobs/{job_id}"
    paper = ResearchPaper(
        source="arxiv",
        external_id="report-no-gaps",
        title="Solar forecasting study",
        abstract="The study evaluated solar forecasts.",
        authors=[],
        doi="10.1234/example",
    )
    db_session.add(paper)
    db_session.flush()
    PaperService.link_papers_to_job(db_session, job_id, [paper])
    save_linked_paper_summary(db_session, job_id, "Summary of the study.", [paper.id])
    summary_id = db_session.scalars(
        select(ResearchSummary.id).where(ResearchSummary.job_id == job_id)
    ).one()
    request = {"summary_id": str(summary_id)}
    if with_empty_analysis:
        analysis = ResearchGapAnalysis(
            job_id=job_id,
            topic=job["topic"],
            selected_paper_ids=[str(paper.id)],
            gaps=[],
        )
        db_session.add(analysis)
        db_session.flush()
        request["gap_analysis_id"] = str(analysis.id)
    db_session.commit()

    response = client.post(f"{job_path}/reports:generate", json=request)

    assert response.status_code == 200, response.text
    assert response.json()["gap_analysis_id"] == request.get("gap_analysis_id")
    report = response.json()["report"]
    assert "Summary of the study." in report
    assert "DOI: 10.1234/example" in report
    assert "Reviewed research gaps" not in report
    assert ("No gaps identified." in report) is with_empty_analysis
    assert client.get(f"{job_path}/reports/latest").json() == {"report": report}

    response = client.post(
        f"{job_path}/reports:generate",
        json={**request, "gap_analysis_id": str(uuid4())},
    )
    assert response.status_code == 404
    assert client.get(f"{job_path}/reports/latest").json() == {"report": report}
