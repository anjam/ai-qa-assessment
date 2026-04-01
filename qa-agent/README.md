# QA Test Case Agent (LangGraph)

The service covers 2 core use cases:
- generates API test cases from Swagger/OpenAPI + textual requirements;
- analyzes automated test results in Allure format.

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
uvicorn app.api.main:app --reload
```

`zsh` note: keep extras in quotes:
```bash
pip install -e '.[dev]'
```

## Environment Variables

Example `.env`:

```env
APP_ENV=dev
LOG_LEVEL=INFO

LLM_PROVIDER=openai
LLM_MODEL=gpt-4o-mini
LLM_TEMPERATURE=0.0
LLM_MAX_TOKENS=4000
OPENAI_API_KEY=
```

If `OPENAI_API_KEY` is not set, the agent works in deterministic/fallback mode.

### Recommended LLM settings for structured output

Use these values when your priority is stable JSON generation for test cases:

```env
LLM_PROVIDER=openai
LLM_MODEL=gpt-4.1
LLM_TEMPERATURE=0.1
LLM_MAX_TOKENS=2000
```

Why this is better for structured output:
- `gpt-4.1` is generally more consistent for schema-like responses.
- `temperature=0.1` reduces randomness and lowers the chance of format drift.
- `max_tokens=2000` helps avoid overlong responses and truncation-related JSON breakage.

## Endpoints

- `GET /health` - healthcheck (`{"status":"ok"}`)
- `POST /qa/run` - test case generation
- `POST /qa/analyze-allure` - Allure results analysis

## Test Case Generation

`POST /qa/run`

Request fields:
- `task` (required): generation task.
- `swagger` (optional): OpenAPI JSON/YAML as a string.
- `swagger_url` (optional): absolute `http/https` URL to OpenAPI.
- `textual_requirements` (optional): business rules in free text.
- `llm_mode` (optional): `prefer` (default) or `require`.
  - `prefer`: use LLM first, fallback to deterministic if LLM fails.
  - `require`: fail request if LLM is unavailable or returns invalid JSON.

If both `swagger` and `swagger_url` are provided, `swagger` has priority.

Example (`swagger_url`):

```bash
curl -X POST http://127.0.0.1:8000/qa/run \
  -H "Content-Type: application/json" \
  -d '{
    "task": "Generate test cases for wallet top-up /wallets/deposit",
    "swagger_url": "http://localhost:3000/openapi.json",
    "textual_requirements": "Rules: userId required; amount > 0 with up to 2 decimals; currency only EUR."
  }'
```

Response:
- `test_cases`: JSON array of test cases
- `flags`: technical flags/warnings
- `debug`: generation diagnostics

Useful `debug` fields:
- `generation_source`: `llm` or `deterministic_fallback`
- `llm_case_count`: number of cases returned by LLM
- `final_case_count`: final number of cases

## Allure Analysis

`POST /qa/analyze-allure`

Provide exactly one source:
- `allure_results`: JSON object/array with results;
- `allure_url`: absolute `http/https` URL to JSON;
- `allure_path`: absolute local path to a JSON file.

Example:

```bash
curl -X POST http://127.0.0.1:8000/qa/analyze-allure \
  -H "Content-Type: application/json" \
  -d '{
    "task": "Analyze nightly run",
    "allure_results": [
      {"name":"test_a","status":"passed"},
      {"name":"test_b","status":"failed","statusDetails":{"message":"AssertionError"}}
    ]
  }'
```

Response:
- `analysis`: final analysis (LLM or deterministic summary)
- `statistics`: aggregated status counts
- `failed_tests`: list of failed tests
- `flaky_tests`: list of flaky tests
- `recommendations`: stabilization recommendations
- `flags`, `debug`: technical diagnostics
