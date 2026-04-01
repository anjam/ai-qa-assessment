from __future__ import annotations

import asyncio
import json
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from fastapi import FastAPI, HTTPException

from app.allure.analyzer import analyze_allure_results
from app.api.schemas import AllureAnalyzeRequest, AllureAnalyzeResponse, QaRunRequest, QaRunResponse
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.graph.builder import build_graph
from app.graph.nodes import NodeDeps
from app.llm.client import LLMSettings, QAAnswerGenerator
from app.llm.prompts import build_allure_analysis_prompt

settings = get_settings()
setup_logging(settings.log_level)

answer_generator = QAAnswerGenerator(
    LLMSettings(
        provider=settings.llm_provider,
        model=settings.llm_model,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
        api_key=settings.openai_api_key,
    )
)

graph = build_graph(NodeDeps(answer_generator=answer_generator))

app = FastAPI(title="QA Test Case Agent")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/qa/run", response_model=QaRunResponse)
async def run_qa(payload: QaRunRequest) -> QaRunResponse:
    swagger_text = await _resolve_swagger_input(payload)
    state = await graph.ainvoke(
        {
            "swagger": swagger_text,
            "textual_requirements": payload.textual_requirements or "",
            "task": payload.task,
            "llm_mode": payload.llm_mode,
        }
    )
    if state.get("llm_hard_fail"):
        reason = state.get("debug", {}).get("llm_failure_reason") or "llm_required_but_generation_failed"
        raise HTTPException(status_code=422, detail=f"LLM generation required but failed: {reason}")
    return QaRunResponse(
        test_cases=state.get("test_cases") or [],
        flags=state.get("flags") or [],
        debug=state.get("debug"),
    )


@app.post("/qa/analyze-allure", response_model=AllureAnalyzeResponse)
async def analyze_allure(payload: AllureAnalyzeRequest) -> AllureAnalyzeResponse:
    raw_allure = await _resolve_allure_input(payload)
    base = analyze_allure_results(raw_allure)
    flags: list[str] = []
    analysis_text = base["summary"]

    if answer_generator.is_enabled:
        try:
            prompt = build_allure_analysis_prompt(
                task=payload.task,
                analysis_payload=json.dumps(base, ensure_ascii=False),
            )
            analysis_text = await answer_generator.generate_from_prompt(prompt)
        except Exception as exc:
            flags.append(f"allure_llm_error:{exc}")
    elif answer_generator.disabled_reason:
        flags.append(f"allure_llm_disabled:{answer_generator.disabled_reason}")

    return AllureAnalyzeResponse(
        analysis=analysis_text,
        statistics=base["statistics"],
        failed_tests=base["failed_tests"],
        flaky_tests=base["flaky_tests"],
        recommendations=base["recommendations"],
        flags=flags,
        debug={"summary": base["summary"]},
    )


async def _resolve_allure_input(payload: AllureAnalyzeRequest) -> object:
    if payload.allure_results is not None:
        return payload.allure_results

    if payload.allure_url:
        parsed = urlparse(payload.allure_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise HTTPException(status_code=400, detail="allure_url must be an absolute http/https URL.")
        return await _load_json_from_url(payload.allure_url)

    if payload.allure_path:
        path = Path(payload.allure_path)
        if not path.is_absolute():
            raise HTTPException(status_code=400, detail="allure_path must be an absolute filesystem path.")
        return await _load_json_from_file(path)

    raise HTTPException(status_code=400, detail="Allure source is missing.")


async def _load_json_from_url(url: str) -> object:
    text = await _load_text_from_url(url, "allure_url")
    return _parse_json_payload(text, source="allure_url")


async def _load_json_from_file(path: Path) -> object:
    try:
        text = await asyncio.to_thread(path.read_text, "utf-8")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to read allure_path: {exc}") from exc
    return _parse_json_payload(text, source="allure_path")


def _parse_json_payload(text: str, source: str) -> object:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"{source} must point to valid JSON. {exc}") from exc


async def _resolve_swagger_input(payload: QaRunRequest) -> str:
    if payload.swagger:
        return payload.swagger
    if payload.swagger_url:
        parsed = urlparse(payload.swagger_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise HTTPException(status_code=400, detail="swagger_url must be an absolute http/https URL.")
        return await _load_text_from_url(payload.swagger_url, "swagger_url")
    return ""


async def _load_text_from_url(url: str, source: str) -> str:
    def _read() -> str:
        req = Request(url, headers={"Accept": "application/json, application/yaml, text/yaml, text/plain, */*"})
        with urlopen(req, timeout=20) as resp:  # noqa: S310 - URL is user-provided by design
            return resp.read().decode("utf-8", errors="replace")

    try:
        return await asyncio.to_thread(_read)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to fetch {source}: {exc}") from exc
