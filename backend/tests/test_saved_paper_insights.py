import json
from dataclasses import replace
from unittest.mock import Mock
from uuid import UUID, uuid4

from sqlalchemy import insert

from app.api.routes import insights as insight_routes
from app.models import ResearchPaper, research_job_papers
from app.services import insight_extraction
from app.services.passage_retrieval import RetrievedPassage


def test_verified_paper_insights_are_saved_and_reused(client, db_session, monkeypatch):
    topic = "How can satellite imagery improve solar forecasts?"
    job = client.post("/research-jobs", json={"topic": topic})
    assert job.status_code == 201, job.text
    job_id = UUID(job.json()["id"])
    paper, other = [
        ResearchPaper(source="arxiv", external_id=str(uuid4()), title=title)
        for title in ("Solar forecast study", "Another study")
    ]
    db_session.add_all([paper, other])
    db_session.flush()
    paper_id, other_id = paper.id, other.id
    db_session.execute(insert(research_job_papers).values(job_id=job_id, paper_id=paper_id))
    db_session.commit()

    path = f"/research-jobs/{job_id}/papers/{paper_id}/insights"
    unlinked_path = f"/research-jobs/{job_id}/papers/{other_id}/insights"
    missing = client.get(path)
    assert missing.status_code == 200, missing.text
    assert missing.json() is None
    for method in ("GET", "POST"):
        assert client.request(method, unlinked_path).status_code == 404

    quote = "We use satellite imagery to estimate solar irradiance."
    passage = RetrievedPassage(
        job_id=job_id,
        paper_id=paper_id,
        passage_text=quote,
        title=paper.title,
        source=paper.source,
        external_id=paper.external_id,
        paper_url=None,
        doi=None,
        cosine_distance=0,
        pdf_url="https://example.org/study.pdf",
        page_number=7,
    )
    retrieval = Mock()
    retrieval.retrieve.return_value = [passage]
    monkeypatch.setattr(insight_routes, "passage_storage_available", lambda db: True)
    monkeypatch.setattr(insight_extraction, "GeminiEmbeddingProvider", Mock())
    monkeypatch.setattr(insight_extraction, "PassageRetrieval", Mock(return_value=retrieval))
    llm = Mock()
    generated = {
        "category": "methodology",
        "paper_id": str(paper_id),
        "passage_number": 1,
        "claim": "The study uses satellite imagery.",
        "evidence_quote": quote,
    }
    llm.generate.return_value = json.dumps({"insights": [
        generated,
        {**generated, "paper_id": str(other_id)},
        {**generated, "evidence_quote": "This quote is absent from the paper."},
    ]})
    monkeypatch.setattr(insight_extraction, "LLMService", Mock(return_value=llm))

    response = client.post(path)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["topic"] == topic
    assert saved["paper_id"] == str(paper_id)
    citation, = saved["insights"]
    assert citation["evidence_quote"] == quote
    assert citation["source_page_url"] == "https://example.org/study.pdf#page=7"
    retrieval.retrieve.assert_called_once_with(job_id, [paper_id], topic, limit=5)

    edited = client.patch(
        f"/research-jobs/{job_id}/paper-search-terms", json={"search_terms": "solar forecasting"}
    )
    assert edited.status_code == 200, edited.text
    assert client.get(path).json() == saved
    assert client.post(path).json() == saved
    llm.generate.assert_called_once()

    db_session.execute(insert(research_job_papers).values(job_id=job_id, paper_id=other_id))
    db_session.commit()
    retrieval.retrieve.return_value = [replace(passage, paper_id=other_id, title=other.title)]
    llm.generate.return_value = json.dumps({
        "insights": [{**generated, "paper_id": str(other_id)}],
    })
    other_response = client.post(unlinked_path)
    assert other_response.status_code == 200, other_response.text

    retry_path = f"{path}:retry"
    retrieval.retrieve.return_value = [passage]
    llm.generate.return_value = json.dumps({
        "insights": [{**generated, "evidence_quote": "Unsupported replacement"}],
    })
    assert client.post(retry_path).status_code == 502
    assert client.get(path).json() == saved

    llm.generate.return_value = json.dumps({"insights": []})
    no_evidence = client.post(retry_path)
    assert no_evidence.status_code == 422, no_evidence.text
    assert client.get(path).json() == saved

    revised_claim = "The method estimates irradiance with satellite imagery."
    llm.generate.return_value = json.dumps({"insights": [{**generated, "claim": revised_claim}]})
    retried = client.post(retry_path)
    assert retried.status_code == 200, retried.text
    assert retried.json()["insights"][0]["claim"] == revised_claim
    assert client.get(path).json() == retried.json()
    assert client.get(unlinked_path).json() == other_response.json()
    retrieval.retrieve.assert_called_with(job_id, [paper_id], topic, limit=5)

    new_topic = "Which datasets support solar forecasting?"
    updated = client.put(f"/research-jobs/{job_id}", json={"topic": new_topic})
    assert updated.status_code == 200, updated.text
    assert client.get(path).json() is None
    llm.generate.return_value = json.dumps({"insights": [
        {**generated, "evidence_quote": "Unsupported replacement"},
    ]})
    assert client.post(path).status_code == 502
    assert client.get(path).json() is None

    llm.generate.return_value = json.dumps({"insights": []})
    empty = client.post(path)
    assert empty.status_code == 200, empty.text
    assert empty.json()["topic"] == new_topic
    assert empty.json()["insights"] == []
    assert client.get(path).json() == empty.json()
