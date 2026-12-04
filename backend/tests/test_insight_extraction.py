import json
from dataclasses import replace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.services.insight_extraction import extract_insights
from app.services.llm_exceptions import LLMProviderError
from app.services.passage_retrieval import RetrievedPassage


@pytest.mark.parametrize("citation", ["valid", "wrong-paper", "wrong-quote", "invalid-json", "corrected-quote"])
def test_insights_require_quotes_from_the_cited_passage(citation):
    passage = RetrievedPassage(
        job_id=uuid4(), paper_id=uuid4(), passage_text="Forecast error fell by 10%.",
        title="Forecasting", source="arxiv", external_id="1234", paper_url=None,
        doi=None, cosine_distance=0.0,
    )
    llm = Mock()
    llm.generate.return_value = json.dumps({"insights": [{
        "category": "finding",
        "claim": "Forecast error decreased.",
        "paper_id": str(uuid4() if citation == "wrong-paper" else passage.paper_id),
        "evidence_quote": "error increased" if citation in ("wrong-quote", "corrected-quote") else "fell by 10%",
    }]})
    if citation == "invalid-json":
        llm.generate.return_value = "unstructured text"

    if citation == "corrected-quote":
        invalid_response = llm.generate.return_value
        llm.generate.side_effect = [
            invalid_response,
            invalid_response.replace("error increased", "fell by 10%"),
        ]
    elif citation != "valid":
        with pytest.raises(LLMProviderError):
            extract_insights("Forecast error", [passage], llm)
        assert llm.generate.call_count == (1 if citation == "invalid-json" else 2)
        return

    insight, = extract_insights("Forecast error", [passage], llm)
    if citation == "corrected-quote":
        assert llm.generate.call_count == 2
        assert "Copy a short exact substring" in llm.generate.call_args.args[0]
    else:
        llm.generate.assert_called_once()
    assert insight.paper_id == passage.paper_id
    assert insight.evidence_quote == "fell by 10%"
    assert insight.external_id == passage.external_id


def test_no_passages_skips_generation():
    llm = Mock()
    assert extract_insights("Forecast error", [], llm) == []
    llm.generate.assert_not_called()


def test_pdf_quote_must_match_the_named_passage_even_for_the_same_paper():
    from dataclasses import replace

    first = RetrievedPassage(
        job_id=uuid4(), paper_id=uuid4(), passage_text="We tested the baseline.",
        title="Study", source="arxiv", external_id="1234", paper_url=None, doi=None,
        cosine_distance=0.0, page_number=2, pdf_url="https://arxiv.org/pdf/1234",
    )
    second = replace(first, passage_text="Error fell by 10%.", page_number=7)
    llm = Mock()
    result = {
        "category": "finding", "claim": "Error decreased.", "paper_id": str(first.paper_id),
        "passage_number": 1, "evidence_quote": "fell by 10%",
    }
    llm.generate.side_effect = [
        json.dumps({"insights": [result]}),
        json.dumps({"insights": [{**result, "passage_number": 2}]}),
    ]

    insight, = extract_insights("Forecast error", [first, second], llm)

    assert llm.generate.call_count == 2
    assert insight.page_number == 7
    assert insight.pdf_url == second.pdf_url


def test_a_bad_citation_does_not_discard_a_verified_insight():
    passage = RetrievedPassage(
        job_id=uuid4(), paper_id=uuid4(), passage_text="Tokenization uses aligned visual units.",
        title="Study", source="arxiv", external_id="1234", paper_url=None, doi=None,
        cosine_distance=0.0, page_number=4, pdf_url="https://arxiv.org/pdf/1234",
    )
    valid = {
        "category": "methodology", "claim": "Tokenization uses visual units.",
        "paper_id": str(passage.paper_id), "passage_number": 1,
        "evidence_quote": "aligned visual units",
    }
    llm = Mock()
    llm.generate.return_value = json.dumps({"insights": [
        {**valid, "evidence_quote": "an invented quotation"}, valid,
    ]})

    insight, = extract_insights("Tokenization", [passage], llm)

    assert insight.evidence_quote == "aligned visual units"
    assert insight.page_number == 4
    llm.generate.assert_called_once()


def test_pdf_ligature_match_keeps_original_source_quote():
    passage = RetrievedPassage(
        job_id=uuid4(), paper_id=uuid4(), passage_text="The model was ﬁne-tuned.",
        title="Study", source="arxiv", external_id="1234", paper_url=None,
        doi=None, cosine_distance=0.0, page_number=4, pdf_url="https://arxiv.org/pdf/1234",
    )
    llm = Mock()
    llm.generate.return_value = json.dumps({"insights": [{
        "category": "methodology", "claim": "The authors fine-tuned the model.",
        "paper_id": str(passage.paper_id), "passage_number": 1,
        "evidence_quote": "model was fine-tuned",
    }]})
    insight, = extract_insights("Fine-tuning", [passage], llm)
    assert insight.evidence_quote == "model was ﬁne-tuned"
    assert insight.evidence_quote in passage.passage_text



@pytest.mark.parametrize("valid_abstract_quote", [True, False])
@pytest.mark.parametrize("pdf_empty", [False, True])
def test_agent_checks_abstract_when_pdf_produces_no_verified_citations(monkeypatch, valid_abstract_quote, pdf_empty):
    from app.services import insight_extraction as extraction

    pdf = RetrievedPassage(
        job_id=uuid4(), paper_id=uuid4(), passage_text="We used graph convolutions.",
        title="Traffic Forecasting", source="arxiv", external_id="1234", paper_url=None,
        doi=None, cosine_distance=0.0, page_number=3, pdf_url="https://arxiv.org/pdf/1234",
    )
    abstract = replace(pdf, passage_text="We forecast road traffic speed.", page_number=None, pdf_url=None)
    retrieval = Mock()
    retrieval.retrieve.side_effect = [[pdf], [abstract]]
    monkeypatch.setattr(extraction, "GeminiEmbeddingProvider", Mock())
    monkeypatch.setattr(extraction, "PassageRetrieval", Mock(return_value=retrieval))
    llm = Mock()
    generated = {
        "category": "methodology", "claim": "The method forecasts traffic speed.",
        "paper_id": str(pdf.paper_id), "passage_number": 1,
        "evidence_quote": "Our models beat every benchmark.",
    }
    wrong = json.dumps({"insights": [generated]})
    checked = json.dumps({"insights": [{**generated, "evidence_quote": "forecast road traffic speed"}]})
    pdf_output = [json.dumps({"insights": []})] if pdf_empty else [wrong, wrong]
    llm.generate.side_effect = pdf_output + ([checked] if valid_abstract_quote else [wrong, wrong])
    monkeypatch.setattr(extraction, "LLMService", Mock(return_value=llm))
    db = Mock()

    if valid_abstract_quote:
        sources, [insight] = extraction.InsightExtractionAgent().run(
            db, pdf.job_id, "Traffic forecasting", [pdf.paper_id],
        )
        assert sources == [abstract]
        assert insight.evidence_quote == "forecast road traffic speed"
        assert insight.page_number is None
        assert insight.source_page_url is None
    else:
        with pytest.raises(extraction.InsightCitationError):
            extraction.InsightExtractionAgent().run(db, pdf.job_id, "Traffic forecasting", [pdf.paper_id])

    retrieval.retrieve.assert_called_with(
        pdf.job_id, [pdf.paper_id], "Traffic forecasting", limit=5, abstracts_only=True,
    )
