import pytest

from apps.ai_dj import narrative
from apps.catalog.search import llm

STATS = {"arc_shape": "STEADY_CRUISE", "top_moods": ["chill"]}
DRAFT = "A steady cruise: the room locked into a consistent chill groove for 5 tracks."


@pytest.fixture
def llm_on(settings_syncq):
    settings_syncq(LLM_ENABLED=True, LLM_API_KEY="k")
    yield
    llm.set_provider(None)


@pytest.mark.django_db
def test_polish_uses_valid_llm_summary(llm_on):
    llm.set_provider(
        llm.FakeLLMProvider({"summary": "The room cruised on a warm chill groove all night long."})
    )
    assert narrative.polish(DRAFT, STATS) == (
        "The room cruised on a warm chill groove all night long.",
        True,
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "result",
    [{"summary": "too short"}, {"nope": 1}, {"summary": "word " * 130}, RuntimeError("boom")],
)
def test_polish_falls_back_to_template(llm_on, result):
    llm.set_provider(llm.FakeLLMProvider(result))
    assert narrative.polish(DRAFT, STATS) == (DRAFT, False)


@pytest.mark.django_db
def test_polish_skips_empty_recap(llm_on):
    fake = llm.FakeLLMProvider({"summary": "x" * 40})
    llm.set_provider(fake)
    assert narrative.polish(narrative.EMPTY, STATS) == (narrative.EMPTY, False)
    assert fake.calls == []
