import inspect
import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from openai import AsyncOpenAI

from app.ai.client import (
    SYSTEM_INSTRUCTIONS,
    FailClosedNoKeyReviewerClient,
    OpenAIReviewerClient,
)
from app.ai.reviewer_service import ReviewerService
from app.ai.schemas import AIReviewerOutput, AIReviewVerdict
from app.strategy.schemas import CandidateAction, ReviewOutcome, StrategyCandidateDTO


@pytest.fixture
def base_candidate() -> StrategyCandidateDTO:
    return StrategyCandidateDTO(
        id="00000000-0000-0000-0000-000000000000",
        market_snapshot_id="00000000-0000-0000-0000-000000000000",
        action=CandidateAction.ENTER_LONG,
        reasons=["All entry conditions met"],
        strategy_version="1.0.0",
        strategy_config_hash="hash",
        input_hash="hash",
        supersedes_candidate_id=None,
        confidence=1.0,
        created_at=datetime.now(UTC),
    )


class MockResponse:
    def __init__(self, output_parsed=None, refusal=None):
        self.output_parsed = output_parsed
        self.refusal = refusal


def test_real_openai_sdk_responses_parse_accepts_client_kwargs():
    """Verify against the real upgraded `openai` SDK that responses.parse accepts our exact kwargs."""
    real_client = AsyncOpenAI(api_key="sk-test-verify-signature")
    sig = inspect.signature(real_client.responses.parse)
    bound = sig.bind(
        model="o3-mini",
        instructions=SYSTEM_INSTRUCTIONS,
        input="Review candidate",
        text_format=AIReviewerOutput,
        store=False,
    )
    assert bound.arguments["model"] == "o3-mini"
    assert bound.arguments["text_format"] is AIReviewerOutput
    assert bound.arguments["store"] is False
    assert "messages" not in sig.parameters


@pytest.mark.asyncio
async def test_responses_parse_exact_invocation_and_indicator_context(monkeypatch, base_candidate):
    """Verify exact SDK invocation kwargs (`instructions`, `input`, `text_format`, `store`) and indicator prompt enrichment."""
    captured_kwargs = {}

    class MockResponsesAPI:
        async def parse(self, *, model, instructions, input, text_format, store):
            captured_kwargs.update(
                {
                    "model": model,
                    "instructions": instructions,
                    "input": input,
                    "text_format": text_format,
                    "store": store,
                }
            )
            return MockResponse(
                output_parsed=AIReviewerOutput(
                    verdict=AIReviewVerdict.CONFIRM,
                    confidence=0.92,
                    reasoning=["EMA20 above EMA50", "RSI healthy"],
                    market_regime="trending_up",
                    warnings=[],
                )
            )

    class MockAsyncOpenAI:
        def __init__(self, api_key, max_retries, timeout):
            assert api_key == "sk-fake-key"
            assert max_retries == 0
            assert timeout == 30.0
            self.responses = MockResponsesAPI()

    monkeypatch.setattr("app.ai.client.AsyncOpenAI", MockAsyncOpenAI)

    client = OpenAIReviewerClient(api_key="sk-fake-key", model="o3-mini")
    indicator_ctx = {
        "symbol": "BTCUSDT",
        "timeframe": "15m",
        "close": Decimal("95120.50"),
        "ema20": Decimal("94800.10"),
        "ema50": Decimal("93950.00"),
        "rsi14": Decimal("58.40"),
        "atr14": Decimal("412.25"),
    }
    out = await client.review_candidate(base_candidate, indicator_context=indicator_ctx)

    assert out is not None
    assert out.verdict == AIReviewVerdict.CONFIRM
    assert out.confidence == 0.92

    assert captured_kwargs["model"] == "o3-mini"
    assert captured_kwargs["instructions"] == SYSTEM_INSTRUCTIONS
    assert captured_kwargs["text_format"] is AIReviewerOutput
    assert captured_kwargs["store"] is False

    prompt_json = captured_kwargs["input"].split("\n", 1)[1]
    parsed_prompt = json.loads(prompt_json)
    assert parsed_prompt["action"] == "ENTER_LONG"
    assert parsed_prompt["indicators"]["symbol"] == "BTCUSDT"
    assert parsed_prompt["indicators"]["close"] == "95120.50"
    assert parsed_prompt["indicators"]["ema20"] == "94800.10"
    assert parsed_prompt["indicators"]["ema50"] == "93950.00"
    assert parsed_prompt["indicators"]["rsi14"] == "58.40"
    assert parsed_prompt["indicators"]["atr14"] == "412.25"


@pytest.mark.asyncio
async def test_responses_parse_refusal_returns_none(monkeypatch, base_candidate):
    class MockResponsesAPI:
        async def parse(self, *, model, instructions, input, text_format, store):
            return MockResponse(output_parsed=None, refusal="I cannot answer that")

    class MockAsyncOpenAI:
        def __init__(self, api_key, max_retries, timeout):
            self.responses = MockResponsesAPI()

    monkeypatch.setattr("app.ai.client.AsyncOpenAI", MockAsyncOpenAI)
    client = OpenAIReviewerClient(api_key="fake")

    out = await client.review_candidate(base_candidate)
    assert out is None


@pytest.mark.asyncio
async def test_responses_parse_empty_fails_closed_in_reviewer_service(monkeypatch, base_candidate):
    class MockResponsesAPI:
        async def parse(self, *, model, instructions, input, text_format, store):
            return MockResponse(output_parsed=None)

    class MockAsyncOpenAI:
        def __init__(self, api_key, max_retries, timeout):
            self.responses = MockResponsesAPI()

    monkeypatch.setattr("app.ai.client.AsyncOpenAI", MockAsyncOpenAI)
    client = OpenAIReviewerClient(api_key="fake")
    service = ReviewerService(client, confidence_threshold=0.65)

    outcome, out = await service.review(base_candidate)
    assert outcome == ReviewOutcome.BLOCKED
    assert out is not None
    assert out.verdict == AIReviewVerdict.ABSTAIN
    assert out.confidence == 0.0


@pytest.mark.asyncio
async def test_fail_closed_no_key_reviewer_always_abstains(base_candidate):
    client = FailClosedNoKeyReviewerClient()
    service = ReviewerService(client, confidence_threshold=0.65)
    outcome, out = await service.review(base_candidate)
    assert outcome == ReviewOutcome.BLOCKED
    assert out is not None
    assert out.verdict == AIReviewVerdict.ABSTAIN
    assert out.confidence == 0.0
