import json

import pytest
from pydantic import ValidationError

from app.api.main import _resolve_allure_input
from app.api.schemas import AllureAnalyzeRequest


def test_allure_request_requires_exactly_one_source():
    with pytest.raises(ValidationError):
        AllureAnalyzeRequest(task="x")

    with pytest.raises(ValidationError):
        AllureAnalyzeRequest(
            allure_results=[],
            allure_url="https://example.com/allure.json",
            task="x",
        )

    model = AllureAnalyzeRequest(allure_url="https://example.com/allure.json")
    assert model.allure_url == "https://example.com/allure.json"


@pytest.mark.asyncio
async def test_allure_request_accepts_absolute_path(tmp_path):
    report = [{"name": "test_a", "status": "passed"}]
    report_path = tmp_path / "allure.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")

    payload = AllureAnalyzeRequest(allure_path=str(report_path.resolve()))
    loaded = await _resolve_allure_input(payload)

    assert isinstance(loaded, list)
    assert loaded[0]["name"] == "test_a"
