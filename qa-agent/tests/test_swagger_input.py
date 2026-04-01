import pytest
from fastapi import HTTPException

from app.api.main import _resolve_swagger_input
from app.api.schemas import QaRunRequest


@pytest.mark.asyncio
async def test_swagger_input_prefers_inline_swagger_over_url():
    payload = QaRunRequest(
        task="t",
        swagger='{"openapi":"3.0.0","paths":{}}',
        swagger_url="https://example.com/openapi.json",
    )
    out = await _resolve_swagger_input(payload)
    assert out.startswith("{")


@pytest.mark.asyncio
async def test_swagger_input_rejects_non_absolute_url():
    payload = QaRunRequest(task="t", swagger_url="/openapi.json")
    with pytest.raises(HTTPException) as exc:
        await _resolve_swagger_input(payload)
    assert exc.value.status_code == 400
    assert "absolute http/https URL" in str(exc.value.detail)
