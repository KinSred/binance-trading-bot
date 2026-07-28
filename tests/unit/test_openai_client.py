from datetime import UTC, datetime

import pytest

from app.ai.client import OpenAIReviewerClient
from app.ai.schemas import AIReviewVerdict
from app.strategy.schemas import CandidateAction, StrategyCandidateDTO


@pytest.fixture
def base_candidate():
    return StrategyCandidateDTO(
        id="00000000-0000-0000-0000-000000000000",
        market_snapshot_id="00000000-0000-0000-0000-000000000000",
        action=CandidateAction.ENTER_LONG,
        reasons=[],
        strategy_version="1.0",
        strategy_config_hash="hash",
        input_hash="hash",
        supersedes_candidate_id=None,
        confidence=0.8,
        created_at=datetime.now(UTC)
    )

class MockParsed:
    def __init__(self, verdict=AIReviewVerdict.CONFIRM, confidence=0.95):
        self.verdict = verdict
        self.confidence = confidence
        self.reasoning = ["Good"]
        self.market_regime = "trending"
        self.warnings = []

class MockResponse:
    def __init__(self, output_parsed=None, refusal=None):
        self.output_parsed = output_parsed
        self.refusal = refusal

@pytest.mark.asyncio
async def test_responses_parse_exists_and_returns_output_parsed(monkeypatch, base_candidate):
    """
    Xác minh responses.parse tồn tại. Kết quả có output_parsed. Parsed output đúng kiểu AIReviewerOutput.
    """
    called_parse = False
    
    class MockResponsesAPI:
        async def parse(self, model, messages, text_format, store):
            nonlocal called_parse
            called_parse = True
            return MockResponse(output_parsed=MockParsed())

    class MockAsyncOpenAI:
        def __init__(self, api_key, max_retries, timeout):
            self.responses = MockResponsesAPI()

    monkeypatch.setattr("app.ai.client.AsyncOpenAI", MockAsyncOpenAI)
    
    client = OpenAIReviewerClient(api_key="fake")
    out = await client.review_candidate(base_candidate)
    
    assert called_parse is True
    assert out.verdict == AIReviewVerdict.CONFIRM
    assert out.confidence == 0.95

@pytest.mark.asyncio
async def test_responses_parse_refusal(monkeypatch, base_candidate):
    class MockResponsesAPI:
        async def parse(self, model, messages, text_format, store):
            return MockResponse(refusal="I cannot answer that")

    class MockAsyncOpenAI:
        def __init__(self, api_key, max_retries, timeout):
            self.responses = MockResponsesAPI()

    monkeypatch.setattr("app.ai.client.AsyncOpenAI", MockAsyncOpenAI)
    client = OpenAIReviewerClient(api_key="fake")
    
    # Based on our implementation, the client just returns response.output_parsed.
    # If refusal happens, output_parsed might be None.
    # The ReviewerService layer handles fail-closed gracefully if it gets a validation error or None.
    # However, let's see how our client behaves. Our client does `return cast(..., response.output_parsed)`
    # Let's ensure it doesn't crash on refusal, but returns whatever is there (likely None).
    out = await client.review_candidate(base_candidate)
    assert out is None

@pytest.mark.asyncio
async def test_responses_parse_empty(monkeypatch, base_candidate):
    class MockResponsesAPI:
        async def parse(self, model, messages, text_format, store):
            return MockResponse(output_parsed=None)

    class MockAsyncOpenAI:
        def __init__(self, api_key, max_retries, timeout):
            self.responses = MockResponsesAPI()

    monkeypatch.setattr("app.ai.client.AsyncOpenAI", MockAsyncOpenAI)
    client = OpenAIReviewerClient(api_key="fake")
    
    out = await client.review_candidate(base_candidate)
    assert out is None
