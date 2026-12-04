import json

import pytest
import requests
import responses

from apps.catalog.search import llm
from apps.catalog.search.parser import parse

VALID = {
    "playlist_title": "3 AM Highway Drive",
    "queries": ["night drive synthwave", "retrowave", "late night highway", "dark synth"],
    "mood_tags": ["dreamy", "chill"],
    "target_bpm": [90, 115],
    "energy": 0.45,
    "languages": [],
}


@pytest.fixture
def llm_on(settings_syncq):
    settings_syncq(
        LLM_ENABLED=True, LLM_API_KEY="k", LLM_BASE_URL="https://llm.test/v1", LLM_MODEL="m"
    )
    yield
    llm.set_provider(None)


@pytest.mark.django_db
def test_disabled_returns_reason():
    assert llm.translate_scene(parse("3am drive")) == (None, "disabled")


@pytest.mark.django_db
def test_valid_translation(llm_on):
    fake = llm.FakeLLMProvider(VALID)
    llm.set_provider(fake)
    result, reason = llm.translate_scene(parse("songs for a 3:00 a.m. driving"))
    assert reason == "ok" and result.playlist_title == "3 AM Highway Drive"
    assert json.loads(fake.calls[0])["scene"] == "songs for a 3:00 a.m. driving"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "bad",
    [
        {**VALID, "queries": ["one"]},
        {**VALID, "target_bpm": [150, 90]},
        {**VALID, "mood_tags": ["angry-ish"]},
        {**VALID, "energy": 2},
        {"nonsense": True},
    ],
)
def test_schema_violations_fall_back(llm_on, bad):
    llm.set_provider(llm.FakeLLMProvider(bad))
    assert llm.translate_scene(parse("rainy evening")) == (None, "invalid_output")


@pytest.mark.django_db
@responses.activate
def test_http_paths_with_real_provider(llm_on):
    url = "https://llm.test/v1/chat/completions"
    responses.post(url, json={"choices": [{"message": {"content": json.dumps(VALID)}}]})
    assert llm.translate_scene(parse("a"))[1] == "ok"
    assert responses.calls[0].request.headers["Authorization"] == "Bearer k"
    body = json.loads(responses.calls[0].request.body)
    assert body["response_format"] == {"type": "json_object"} and body["temperature"] == 0.4

    responses.replace(responses.POST, url, json={"choices": [{"message": {"content": "not json"}}]})
    assert llm.translate_scene(parse("b"))[1] == "invalid_output"

    responses.replace(responses.POST, url, status=503)
    assert llm.translate_scene(parse("c"))[1] == "http_error"

    responses.replace(responses.POST, url, body=requests.Timeout())
    assert llm.translate_scene(parse("d"))[1] == "timeout"


@pytest.mark.django_db
def test_bucket_empty_falls_back(llm_on, settings_syncq):
    settings_syncq(LLM_RPM=1, LLM_RPD=900)
    llm.set_provider(llm.FakeLLMProvider(VALID))
    assert llm.translate_scene(parse("x"))[1] == "ok"
    assert llm.translate_scene(parse("y")) == (None, "rate_limited")
