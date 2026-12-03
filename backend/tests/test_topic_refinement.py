import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.services import topic_refinement_agent as refinement
from app.services.llm_exceptions import LLMConfigurationError


REFINE_TOPIC = "/research-jobs/refine-topic"
SUGGESTIONS = {
    "research_question": "How do retrieval methods affect open-domain question answering?",
    "keywords": ["information retrieval", "question answering"],
    "search_phrases": ["dense sparse retrieval open-domain question answering"],
    "scope": "Proposed focus on benchmark studies that evaluate retrieval methods.",
}


@pytest.fixture
def agent_run(monkeypatch):
    run = AsyncMock()
    monkeypatch.setattr(refinement, "GeminiProvider", Mock())
    monkeypatch.setattr(refinement, "GeminiChatClient", Mock())
    monkeypatch.setattr(refinement, "Agent", Mock(return_value=SimpleNamespace(run=run)))
    return run


def test_refinement_returns_suggestions_without_creating_job(client, agent_run):
    agent_run.return_value = SimpleNamespace(text="```json\n" + json.dumps(SUGGESTIONS) + "\n```")

    response = client.post(REFINE_TOPIC, json={"topic": "  AI  "})

    assert response.status_code == 200, response.text
    assert response.json() == SUGGESTIONS
    assert json.loads(agent_run.await_args.args[0]) == {"topic": "AI"}
    assert client.get("/research-jobs").json() == []


def test_refinement_requires_sign_in(anonymous_client, agent_run):
    assert anonymous_client.post(REFINE_TOPIC, json={"topic": "Solar energy"}).status_code == 401
    agent_run.assert_not_awaited()


def test_refinement_rejects_blank_topic(client, agent_run):
    assert client.post(REFINE_TOPIC, json={"topic": "   "}).status_code == 422
    agent_run.assert_not_awaited()


@pytest.mark.parametrize("output", ["", "Not JSON", json.dumps({**SUGGESTIONS, "keywords": []})])
def test_refinement_rejects_invalid_provider_output(client, agent_run, output):
    agent_run.return_value = SimpleNamespace(text=output)
    response = client.post(REFINE_TOPIC, json={"topic": "Solar energy"})
    assert response.status_code == 502, response.text


def test_refinement_handles_provider_error(client, agent_run):
    agent_run.side_effect = RuntimeError("private provider detail")
    response = client.post(REFINE_TOPIC, json={"topic": "Solar energy"})
    assert response.status_code == 502, response.text
    assert "private provider detail" not in response.text


def test_refinement_handles_missing_configuration(client, monkeypatch):
    monkeypatch.setattr(refinement, "GeminiProvider", Mock(side_effect=LLMConfigurationError("missing")))
    response = client.post(REFINE_TOPIC, json={"topic": "Solar energy"})
    assert response.status_code == 503, response.text
