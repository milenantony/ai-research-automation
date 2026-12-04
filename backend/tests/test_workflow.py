from collections import Counter
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import httpx
import pytest
from anyio import fail_after, run, sleep, to_thread
from fastapi import HTTPException

from app.api.routes import research, workflow
from app.database import SessionLocal
from app.main import app
from app.models import ResearchJob, ResearchPaper, ResearchPaperInsights, ResearchWorkflowRun
from app.schemas.research import GapAnalysisResponse, TopicRefinementResponse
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
            raise HTTPException(422, "Paper extraction could not verify the evidence.")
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
    assert failed["can_continue_partial"]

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



def test_guided_workflow_requires_both_decisions(client, db_session, monkeypatch):
    from app.services.paper_retrieval.arxiv import ArxivClient, ArxivPaper
    from app.services.paper_retrieval.semantic_scholar import SemanticScholarClient

    refinement = AsyncMock(return_value=TopicRefinementResponse(
        research_question="How do solar forecast models compare?",
        keywords=["solar forecasting"],
        search_phrases=["solar irradiance forecasting"],
        scope="Focus on short-term forecasts.",
    ))
    paper = ArxivPaper(
        external_id=str(uuid4()), title="Solar study", abstract="Forecast results.",
        authors=[], published_date=None, paper_url=None, pdf_url=None, doi=None,
    )
    arxiv = AsyncMock(return_value=[paper])
    monkeypatch.setattr(workflow, "run_workflow", workflow_runner._run_workflow)
    monkeypatch.setattr(workflow_runner, "SessionLocal", lambda: nullcontext(db_session))
    monkeypatch.setattr(workflow_runner, "refine_research_topic", refinement)
    monkeypatch.setattr(ArxivClient, "search", arxiv)
    monkeypatch.setattr(SemanticScholarClient, "search", AsyncMock(return_value=[]))

    started = client.post("/research-jobs/workflow:start", json={"topic": "Solar energy"})
    assert started.status_code == 202, started.text
    path = f"/research-jobs/{started.json()['id']}"
    pending = client.get(f"{path}/workflow").json()
    assert (pending["stage"], pending["status"]) == ("review_topic", "paused")
    assert pending["topic_suggestions"]["search_phrases"] == ["solar irradiance forecasting"]
    arxiv.assert_not_awaited()
    assert client.post(f"{path}/workflow:resume").status_code == 409

    accepted = client.post(f"{path}/workflow:approve-topic", json={
        "topic": "Which models forecast solar irradiance?",
        "search_terms": "solar irradiance ground stations",
    })
    assert accepted.status_code == 202, accepted.text
    arxiv.assert_awaited_once_with("solar irradiance ground stations", max_results=5)
    waiting = client.get(f"{path}/workflow").json()
    assert (waiting["stage"], waiting["status"]) == ("select_papers", "paused")
    assert waiting["paper_tasks"] == []
    [selected] = client.get(f"{path}/papers").json()

    worker = Mock()
    monkeypatch.setattr(workflow, "run_workflow", worker)
    queued = client.post(f"{path}/workflow", json={"paper_ids": [selected["id"]]})
    assert queued.status_code == 202, queued.text
    assert queued.json()["stage"] == "insights"
    worker.assert_called_once_with(UUID(started.json()["id"]))



@pytest.mark.parametrize("status, failures, delays, expected", [
    (502, 1, (2,), "paused"),
    (429, 3, (2, 4), "failed"),
    (422, 1, (), "failed"),
])
def test_stage_retry_schedule_and_limit(client, db_session, monkeypatch, status, failures, delays, expected):
    clock = datetime.now(timezone.utc)
    monkeypatch.setattr(workflow_runner, "_now", lambda: clock)
    monkeypatch.setattr(workflow_runner, "SessionLocal", lambda: nullcontext(db_session))
    monkeypatch.setattr(workflow, "run_workflow", workflow_runner._run_workflow)
    refinement = AsyncMock(side_effect=[HTTPException(status, "Provider failure")] * failures + [
        TopicRefinementResponse(research_question="How do solar forecasts compare?", keywords=["solar"],
                                search_phrases=["solar forecast"], scope="Short-term forecasts"),
    ])
    monkeypatch.setattr(workflow_runner, "refine_research_topic", refinement)

    response = client.post("/research-jobs/workflow:start", json={"topic": "Solar energy"})
    assert response.status_code == 202
    job_id = UUID(response.json()["id"])
    state = db_session.get(ResearchWorkflowRun, job_id)
    for delay in delays:
        assert state.status == "queued"
        assert state.retry_at == clock + timedelta(seconds=delay)
        attempts = refinement.await_count
        run(to_thread.run_sync, workflow_runner.recover_ready_workflows)
        assert refinement.await_count == attempts
        clock += timedelta(seconds=delay)
        run(to_thread.run_sync, workflow_runner.recover_ready_workflows)

    assert state.status == expected
    assert state.retry_at is None
    attempts = refinement.await_count
    run(to_thread.run_sync, workflow_runner.recover_ready_workflows)
    assert refinement.await_count == attempts == failures + (expected == "paused")

    if expected == "failed":
        assert client.post(f"/research-jobs/{job_id}/workflow:resume").status_code == 202
        assert state.status == "paused"
        assert state.retry_count == 0


def test_recovers_interrupted_papers_without_repeating_saved_work(client, db_session, monkeypatch):
    created = client.post("/research-jobs", json={"topic": "Solar forecast uncertainty"})
    job_id = UUID(created.json()["id"])
    saved, interrupted, failed = [uuid4() for _ in range(3)]
    state = ResearchWorkflowRun(
        job_id=job_id, topic=created.json()["topic"], stage="insights", status="running",
        paper_tasks=[
            {"paper_id": str(saved), "status": "completed", "attempts": 1, "insight_count": 2},
            {"paper_id": str(interrupted), "status": "running", "attempts": 1},
            {"paper_id": str(failed), "status": "failed", "attempts": 1, "error": "Invalid paper"},
        ],
    )
    db_session.add(state)
    db_session.commit()
    clock = datetime.now(timezone.utc)
    paper_worker = Mock(side_effect=[HTTPException(504, "Timed out"), 3])
    monkeypatch.setattr(workflow_runner, "SessionLocal", lambda: nullcontext(db_session))
    monkeypatch.setattr(workflow_runner, "_process_paper", paper_worker)
    monkeypatch.setattr(workflow_runner, "_now", lambda: clock)

    # The same transaction lock used by the API prevents recovery from claiming this job.
    with SessionLocal() as lock:
        assert workflow.lock_workflow_request(lock, job_id)
        run(to_thread.run_sync, workflow_runner.recover_ready_workflows)
        paper_worker.assert_not_called()

    run(to_thread.run_sync, workflow_runner.recover_ready_workflows)
    assert state.status == "queued"
    assert state.retry_at == clock + timedelta(seconds=2)
    paper_worker.assert_called_once_with(job_id, interrupted)
    clock += timedelta(seconds=2)
    run(to_thread.run_sync, workflow_runner.recover_ready_workflows)
    assert state.status == "failed"
    assert [task["status"] for task in state.paper_tasks] == ["completed", "completed", "failed"]
    assert [task["attempts"] for task in state.paper_tasks] == [1, 3, 1]
    assert paper_worker.call_count == 2


def test_lifespan_recovers_queued_and_running_work_without_a_request(db_session, monkeypatch):
    jobs = [ResearchJob(topic="Solar forecast uncertainty") for _ in range(3)]
    db_session.add_all(jobs)
    db_session.flush()
    states = [ResearchWorkflowRun(job_id=job.id, topic=job.topic, stage=stage, status=status, paper_tasks=[])
              for job, (stage, status) in zip(jobs, [
                  ("refine_topic", "queued"), ("refine_topic", "running"), ("select_papers", "paused"),
              ])]
    db_session.add_all(states)
    db_session.commit()
    monkeypatch.setattr(workflow_runner, "SessionLocal", lambda: nullcontext(db_session))
    refine = AsyncMock(return_value=TopicRefinementResponse(
        research_question="How do solar forecasts compare?", keywords=["solar"],
        search_phrases=["solar forecast"], scope="Short-term forecasts",
    ))
    monkeypatch.setattr(workflow_runner, "refine_research_topic", refine)

    async def boot():
        async with app.router.lifespan_context(app):
            with fail_after(3):
                while any(state.stage == "refine_topic" for state in states):
                    await sleep(0.01)

    run(boot)
    assert [(state.stage, state.status) for state in states] == [
        ("review_topic", "paused"), ("review_topic", "paused"), ("select_papers", "paused"),
    ]
    assert refine.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("provider_status, retryable", [(503, True), (401, False)])
async def test_discovery_retry_classifies_wrapped_provider_failures(provider_status, retryable):
    from app.services.paper_retrieval.arxiv import ArxivAPIError
    from app.services.paper_retrieval.semantic_scholar import SemanticScholarAPIError
    from app.services.paper_retrieval_service import PaperRetrievalError, PaperRetrievalService

    request = httpx.Request("GET", "https://example.org")
    errors = [ArxivAPIError("arXiv unavailable"), SemanticScholarAPIError("Semantic Scholar unavailable")]
    for error in errors:
        error.__cause__ = httpx.HTTPStatusError("Request failed", request=request,
                                               response=httpx.Response(provider_status))
    retrieval = PaperRetrievalService(*(Mock(search=AsyncMock(side_effect=error)) for error in errors))
    with pytest.raises(PaperRetrievalError) as error:
        await retrieval.search("solar forecasts")
    assert workflow_runner._is_transient(error.value) is retryable



@pytest.mark.parametrize("verified_count", [0, 1])
def test_partial_completion_requires_verified_evidence_and_records_omissions(
    client, db_session, monkeypatch, verified_count,
):
    created = client.post("/research-jobs", json={"topic": "Solar forecast uncertainty"}).json()
    job_id = UUID(created["id"])
    root = f"/research-jobs/{job_id}"
    papers = [ResearchPaper(source="arxiv", external_id=str(uuid4()), title=title)
              for title in ("Verified Study", "Unavailable Study", "Empty Study")]
    db_session.add_all(papers)
    db_session.flush()
    PaperService.link_papers_to_job(db_session, job_id, papers)
    states = [("completed", verified_count, None), ("failed", None, "Provider refused this paper"),
              ("completed", 0, None)]
    workflow_state = ResearchWorkflowRun(
        job_id=job_id, topic=created["topic"], stage="insights", status="failed",
        paper_tasks=[dict(paper_id=str(paper.id), status=status, attempts=1, insight_count=count, error=error)
                     for paper, (status, count, error) in zip(papers, states)],
    )
    db_session.add(workflow_state)
    evidence = {
        "paper_id": str(papers[0].id), "source": "arxiv", "title": papers[0].title,
        "external_id": papers[0].external_id, "category": "methodology",
        "claim": "The study measures forecast error.", "evidence_quote": "Observed forecasts.",
        "paper_url": None, "doi": None,
    }
    db_session.add(ResearchPaperInsights(job_id=job_id, paper_id=papers[0].id, topic=created["topic"],
                                       generated_at=datetime.now(timezone.utc), insights=[evidence] if verified_count else []))
    db_session.commit()
    monkeypatch.setattr(workflow, "run_workflow", workflow_runner._run_workflow)
    monkeypatch.setattr(workflow_runner, "SessionLocal", lambda: nullcontext(db_session))
    summarize = Mock(return_value=research.ResearchSummaryResponse(
        job_id=job_id, topic=created["topic"], summary="Verified source summary",
    ))
    monkeypatch.setattr(research, "_generate_summary", summarize)
    analyze = AsyncMock(return_value=GapAnalysisResponse(job_id=job_id, topic=created["topic"], gaps=[]))
    monkeypatch.setattr(research, "GapAnalysisAgent", Mock(return_value=Mock(run=analyze)))
    assert client.get(f"{root}/workflow").json()["can_continue_partial"] is bool(verified_count)
    settings = client.patch(f"{root}/report-preferences", json={
        "hidden_report_sections": ["literature_review", "methods_comparison", "research_gaps"],
    })
    assert settings.status_code == 200, settings.text
    result = client.post(f"{root}/workflow:continue-partial")
    if not verified_count:
        assert result.status_code == 409
        assert workflow_state.stage == "insights"
        summarize.assert_not_called()
        return

    assert result.status_code == 202, result.text
    result = client.get(f"{root}/workflow").json()
    assert result["status"] == "completed"
    assert [task["status"] for task in result["paper_tasks"]] == ["completed", "omitted", "omitted"]
    assert client.post(f"{root}/workflow:continue-partial").status_code == 409
    context = summarize.call_args.args[1]
    assert "Verified Study" in context
    assert "Unavailable Study" not in context and "Empty Study" not in context
    [insight] = analyze.await_args.args[2]
    assert insight.paper_id == papers[0].id

    report = client.get(f"{root}/reports/latest").json()["report"]
    assert "## Literature review" not in report and "## Methods comparison" not in report
    assert "## Research gaps" not in report
    assert "## Research summary" in report and "## References" in report
    body, omissions = report.split("## Papers omitted from this report")
    assert "Verified Study" in body and "Unavailable Study" not in body and "Empty Study" not in body
    assert "Unavailable Study" in omissions and "Provider refused this paper" in omissions
    assert "Empty Study" in omissions and "No verified insights were found" in omissions
    regenerated = client.post(f"{root}/reports:generate", json={
        "summary_id": str(workflow_state.summary_id), "gap_analysis_id": str(workflow_state.gap_analysis_id),
    })
    assert regenerated.status_code == 200, regenerated.text
    assert regenerated.json()["report"] == report



@pytest.mark.parametrize("provider_status, retryable", [(429, True), (401, False)])
def test_summary_retry_classifies_wrapped_provider_status(monkeypatch, provider_status, retryable):
    from app.services.llm_exceptions import LLMProviderError

    def generate_summary(**kwargs):
        try:
            response = httpx.Response(provider_status, request=httpx.Request("GET", "https://example.org"))
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise LLMProviderError("Summary provider failed") from exc

    monkeypatch.setattr(research, "ResearchWorkflow", lambda: Mock(generate_summary=generate_summary))
    job = ResearchJob(id=uuid4(), topic="Solar forecast uncertainty")
    with pytest.raises(HTTPException) as error:
        research._generate_summary(job, "Hourly forecast observations.")
    assert error.value.status_code == 502
    assert workflow_runner._is_transient(error.value) is retryable
