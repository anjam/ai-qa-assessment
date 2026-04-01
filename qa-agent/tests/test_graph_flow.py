import pytest
import json

from app.graph.builder import build_graph
from app.graph.nodes import NodeDeps


@pytest.mark.asyncio
async def test_graph_returns_test_cases_without_llm():
    graph = build_graph(NodeDeps(answer_generator=None))

    state = await graph.ainvoke(
        {
            "task": "Generate transfer test cases",
            "swagger": "{\"paths\": {\"/wallets/transfer\": {\"post\": {}}}}",
            "textual_requirements": "Transfer should be successful with valid sender/receiver.",
        }
    )

    test_cases = state.get("test_cases") or []
    assert len(test_cases) >= 1
    assert test_cases[0]["id"].startswith("TC-")
    assert "expectedResponse" in test_cases[0]


@pytest.mark.asyncio
async def test_graph_rule_based_fallback_covers_name_email_constraints():
    graph = build_graph(NodeDeps(answer_generator=None))
    state = await graph.ainvoke(
        {
            "task": "Generate test cases for user creation",
            "swagger": "{\"openapi\":\"3.0.0\",\"paths\":{\"/usres\":{\"post\":{}}}}",
            "textual_requirements": (
                "Rules: name : required, string 1-100 characters. "
                "email : required, string, must be unique in the system and have a valid email format."
            ),
        }
    )

    cases = state.get("test_cases") or []
    assert len(cases) >= 8
    assert any(c.get("endpoint") == "/usres" for c in cases)
    titles = " ".join(str(c.get("title", "")).lower() for c in cases)
    assert "duplicate" in titles
    assert "bva" not in titles
    assert "[ep]" not in titles
    for c in cases:
        if str(c.get("type", "")).lower() == "positive":
            assert isinstance(c.get("expectedResponse", {}).get("body"), dict)
    with_pre = [c for c in cases if c.get("preconditions")]
    assert len(with_pre) >= 1
    assert isinstance(with_pre[0]["preconditions"][0], dict)


@pytest.mark.asyncio
async def test_graph_uses_swagger_success_response_schema_for_positive_body():
    swagger = {
        "openapi": "3.0.0",
        "paths": {
            "/users": {
                "post": {
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["name", "email"],
                                    "properties": {
                                        "name": {"type": "string", "minLength": 1, "maxLength": 100},
                                        "email": {"type": "string", "format": "email"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "201": {
                            "description": "Created",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "required": ["id", "status"],
                                        "properties": {
                                            "id": {"type": "string"},
                                            "status": {"type": "string", "enum": ["CREATED"]},
                                            "traceId": {"type": "string"},
                                        },
                                    }
                                }
                            },
                        }
                    },
                }
            }
        },
    }
    graph = build_graph(NodeDeps(answer_generator=None))
    state = await graph.ainvoke(
        {
            "task": "Generate test cases for user creation",
            "swagger": json.dumps(swagger),
            "textual_requirements": "email must be unique",
        }
    )

    cases = state.get("test_cases") or []
    positive = next((c for c in cases if str(c.get("type", "")).lower() == "positive"), None)
    assert positive is not None
    resp = positive.get("expectedResponse", {})
    assert resp.get("statusCode") == 201
    assert resp.get("body", {}).get("id")
    assert resp.get("body", {}).get("status") == "CREATED"


@pytest.mark.asyncio
async def test_graph_infers_deposit_fields_from_text_requirements_when_swagger_missing():
    graph = build_graph(NodeDeps(answer_generator=None))
    state = await graph.ainvoke(
        {
            "task": "Generate test cases for /wallets/deposit",
            "textual_requirements": (
                "Rules: userId : required, must refer to an existing user. "
                "amount : required, number more then 0, up to two decimal places. "
                "currency : currently only EUR is supported."
            ),
        }
    )
    cases = state.get("test_cases") or []
    assert len(cases) >= 6
    assert any(c.get("endpoint") == "/wallets/deposit" for c in cases)
    body_dump = " ".join(json.dumps(c.get("request", {}), ensure_ascii=False) for c in cases).lower()
    assert "userid" in body_dump
    assert "amount" in body_dump
    assert "currency" in body_dump
    assert any("/wallets/deposit" == c.get("endpoint") for c in cases)

    amount_values = []
    currency_values = []
    for case in cases:
        body = case.get("request", {}).get("body", {})
        if isinstance(body, dict):
            if "amount" in body:
                amount_values.append(body["amount"])
            if "currency" in body:
                currency_values.append(body["currency"])
    assert any(isinstance(v, float) and len(str(v).split(".")[-1]) > 2 for v in amount_values)
    assert any(v == "EUR" for v in currency_values)
    assert any(v == "__invalid_enum__" for v in currency_values)
    assert any(
        str(c.get("expectedResponse", {}).get("statusCode")) == "404"
        for c in cases
        if "non-existing user" in str(c.get("title", "")).lower()
    )


@pytest.mark.asyncio
async def test_graph_uses_correct_swagger_path_schema_for_wallet_deposit_task():
    swagger = {
        "openapi": "3.0.3",
        "paths": {
            "/users": {
                "post": {
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["name", "email"],
                                    "properties": {
                                        "name": {"type": "string", "minLength": 1, "maxLength": 100},
                                        "email": {"type": "string", "format": "email"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"201": {"description": "created"}},
                }
            },
            "/wallets/deposit": {
                "post": {
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["userId", "amount", "currency"],
                                    "properties": {
                                        "userId": {"type": "string"},
                                        "amount": {"type": "number", "minimum": 0.01},
                                        "currency": {"type": "string", "enum": ["EUR"]},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "ok"}},
                }
            },
        },
    }
    graph = build_graph(NodeDeps(answer_generator=None))
    state = await graph.ainvoke(
        {
            "task": "Generate test cases for /wallets/deposit",
            "swagger": json.dumps(swagger),
            "textual_requirements": "amount: required, number more then 0. currency: only EUR is supported.",
        }
    )

    cases = state.get("test_cases") or []
    assert any(c.get("endpoint") == "/wallets/deposit" for c in cases)
    body_dump = " ".join(json.dumps(c.get("request", {}), ensure_ascii=False) for c in cases).lower()
    assert "userid" in body_dump
    assert "amount" in body_dump
    assert "currency" in body_dump
    assert "name" not in body_dump
    assert "email" not in body_dump
