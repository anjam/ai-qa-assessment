from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.context.context_builder import build_unified_context
from app.graph.state import GraphState
from app.llm.client import QAAnswerGenerator
from app.llm.prompts import (
    build_testcase_critic_prompt,
    build_testcase_generation_prompt_compact,
    build_testcase_generation_prompt,
    build_testcase_json_repair_prompt,
    build_testcase_refine_prompt,
)

logger = logging.getLogger(__name__)


class NodeDeps:
    def __init__(self, answer_generator: QAAnswerGenerator | None = None) -> None:
        self.answer_generator = answer_generator


def _is_length_limit_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "lengthfinishreasonerror" in msg or "length limit was reached" in msg


def _preview_text(value: str, limit: int = 2500) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + "...<truncated>"


def _extract_json_object(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _extract_json_array(text: str) -> list[dict[str, Any]] | None:
    text = text.strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [x for x in parsed if isinstance(x, dict)]
        if isinstance(parsed, dict) and isinstance(parsed.get("test_cases"), list):
            return [x for x in parsed["test_cases"] if isinstance(x, dict)]
        return None
    except json.JSONDecodeError:
        pass

    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.S | re.I)
    if fenced:
        try:
            parsed = json.loads(fenced.group(1))
            if isinstance(parsed, list):
                return [x for x in parsed if isinstance(x, dict)]
            if isinstance(parsed, dict) and isinstance(parsed.get("test_cases"), list):
                return [x for x in parsed["test_cases"] if isinstance(x, dict)]
        except json.JSONDecodeError:
            pass

    match = re.search(r"\[.*\]", text, flags=re.S)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, list):
            return [x for x in parsed if isinstance(x, dict)]
        if isinstance(parsed, dict) and isinstance(parsed.get("test_cases"), list):
            return [x for x in parsed["test_cases"] if isinstance(x, dict)]
    except json.JSONDecodeError:
        return None
    return None


def _normalize_test_cases(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for i, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            continue
        endpoint = str(case.get("endpoint", "")).strip()
        method = str(case.get("method", "POST")).upper().strip() or "POST"
        title = str(case.get("title", "")).strip()
        t = str(case.get("type", "")).lower().strip()
        if t not in {"positive", "negative", "edge"}:
            t = "negative"
        request = case.get("request")
        if not isinstance(request, dict):
            request = {"body": {}}
        expected = case.get("expectedResponse")
        if not isinstance(expected, dict):
            expected = {}
        status_code = expected.get("statusCode")
        if not isinstance(status_code, int):
            expected["statusCode"] = 200 if t == "positive" else 400
        if t == "positive" and "body" not in expected:
            expected["body"] = {"result": "$NOT_NULL$"}

        new_case: dict[str, Any] = {
            "id": f"TC-{i:03d}",
            "endpoint": endpoint or "/unknown",
            "method": method,
            "title": title or f"Generated case #{i}",
            "type": t,
            "request": request,
            "expectedResponse": expected,
        }

        pre = case.get("preconditions")
        if isinstance(pre, list) and pre:
            norm_pre: list[dict[str, Any]] = []
            for j, p in enumerate(pre, start=1):
                if isinstance(p, dict):
                    pid = str(p.get("id", f"PC-{j:03d}"))
                    ptitle = str(p.get("title", "Precondition setup"))
                    preq = p.get("request") if isinstance(p.get("request"), dict) else {"action": "setup"}
                    presp = p.get("expectedResponse") if isinstance(p.get("expectedResponse"), dict) else {"statusCode": 200}
                    norm_pre.append({"id": pid, "title": ptitle, "request": preq, "expectedResponse": presp})
                elif isinstance(p, str) and p.strip():
                    norm_pre.append(
                        {
                            "id": f"PC-{j:03d}",
                            "title": p.strip(),
                            "request": {"action": p.strip()},
                            "expectedResponse": {"statusCode": 200},
                        }
                    )
            if norm_pre:
                new_case["preconditions"] = norm_pre

        normalized.append(new_case)
    return normalized


def _prioritize_issues(issues: list[str], limit: int = 12) -> list[str]:
    def score(issue: str) -> int:
        s = issue.lower()
        points = 0
        for token in (
            "missing keys",
            "statuscode",
            "expectedresponse.body",
            "uncovered swagger endpoints",
            "required",
            "missing",
            "non-json",
            "endpoint",
            "method",
            "unique",
            "format",
            "decimal",
            "minimum",
            "maximum",
        ):
            if token in s:
                points += 1
        return points

    ranked = sorted(set(issues), key=lambda x: score(x), reverse=True)
    return ranked[:limit]


def _fallback_test_case(task: str) -> list[dict[str, Any]]:
    return [
        {
            "id": "TC-001",
            "endpoint": "/unknown",
            "method": "POST",
            "title": f"Basic flow for task: {task[:80]}",
            "type": "positive",
            "preconditions": [
                {
                    "id": "PC-001",
                    "title": "System/API availability check",
                    "request": {"action": "health check"},
                    "expectedResponse": {"statusCode": 200, "status": "OK"},
                }
            ],
            "request": {
                "note": "Fill request based on Swagger schema",
            },
            "expectedResponse": {
                "statusCode": 200,
                "status": "SUCCESS",
                "body": {"result": "ok"},
            },
        }
    ]


def _parse_swagger_doc(swagger_text: str | None) -> dict[str, Any] | None:
    if not swagger_text:
        return None
    try:
        parsed = json.loads(swagger_text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        pass

    # Optional YAML support for OpenAPI specs served as YAML.
    try:
        import yaml  # type: ignore

        parsed = yaml.safe_load(swagger_text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _resolve_local_ref(doc: dict[str, Any], value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    ref = value.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return value
    cur: Any = doc
    for key in ref[2:].split("/"):
        if not isinstance(cur, dict) or key not in cur:
            return value
        cur = cur[key]
    return cur if isinstance(cur, dict) else value


def _extract_primary_operation(swagger_text: str | None) -> tuple[str, str, dict[str, Any] | None, dict[str, Any] | None]:
    doc = _parse_swagger_doc(swagger_text)
    if not doc:
        eps = sorted(_extract_swagger_endpoints(swagger_text))
        if eps:
            return eps[0], "POST", None, None
        return "/unknown", "POST", None, None

    paths = doc.get("paths")
    if not isinstance(paths, dict) or not paths:
        return "/unknown", "POST", None, doc
    endpoint = str(next(iter(paths.keys())))
    methods = paths.get(endpoint, {})
    if not isinstance(methods, dict) or not methods:
        return endpoint, "POST", None, doc
    method = str(next(iter(methods.keys()))).upper()
    operation = methods.get(method.lower()) if isinstance(methods.get(method.lower()), dict) else methods.get(next(iter(methods.keys())))
    return endpoint, method, operation if isinstance(operation, dict) else None, doc


def _extract_endpoint_from_task(task: str | None) -> str | None:
    if not task:
        return None
    match = re.search(r"(/[\w\-./{}]+)", task)
    if match:
        return match.group(1)
    return None


def _extract_method_from_task(task: str | None) -> str | None:
    if not task:
        return None
    match = re.search(r"\b(GET|POST|PUT|PATCH|DELETE)\b", task, flags=re.I)
    if match:
        return match.group(1).upper()
    return None


def _extract_operation_for_endpoint(
    doc: dict[str, Any] | None,
    endpoint: str | None,
    preferred_method: str | None = None,
) -> tuple[str | None, dict[str, Any] | None]:
    if not doc or not endpoint:
        return None, None
    paths = doc.get("paths")
    if not isinstance(paths, dict):
        return None, None
    endpoint_item = paths.get(endpoint)
    if not isinstance(endpoint_item, dict):
        return None, None

    if preferred_method:
        op = endpoint_item.get(preferred_method.lower())
        if isinstance(op, dict):
            return preferred_method.upper(), op

    for m in ("post", "put", "patch", "get", "delete"):
        op = endpoint_item.get(m)
        if isinstance(op, dict):
            return m.upper(), op
    return None, None


def _infer_fields_from_requirements(textual_requirements: str | None) -> dict[str, dict[str, Any]]:
    req = textual_requirements or ""
    # Captures patterns like "userId : required, ...".
    names = re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*", req)
    out: dict[str, dict[str, Any]] = {}
    lowered = req.lower()
    for raw_name in names:
        name = str(raw_name)
        lname = name.lower()
        meta: dict[str, Any] = {"type": "string", "required": True}

        if "amount" in lname or "price" in lname or "sum" in lname:
            meta["type"] = "number"
            meta["minimum"] = 0.01
            if re.search(r"(two|2)\s+decimal places?", req, flags=re.I):
                meta["decimal_places"] = 2
        if "id" == lname or lname.endswith("id"):
            meta["type"] = "string"
        if "currency" in lname:
            meta["type"] = "string"
            enum_match = re.search(r"only\s+([A-Z]{3})\s+is supported", req, flags=re.I)
            if enum_match:
                meta["enum"] = [enum_match.group(1).upper()]
        if "email" in lname or "email format" in lowered:
            meta["format"] = "email"
        if "required" not in lowered:
            meta["required"] = False
        out[name] = meta
    return out


def _extract_request_schema(doc: dict[str, Any] | None, operation: dict[str, Any] | None) -> dict[str, Any] | None:
    if not doc or not operation:
        return None
    request_body = operation.get("requestBody")
    request_body = _resolve_local_ref(doc, request_body)
    if not isinstance(request_body, dict):
        return None
    content = request_body.get("content")
    if not isinstance(content, dict):
        return None
    media = content.get("application/json")
    if not isinstance(media, dict):
        media = next((v for v in content.values() if isinstance(v, dict)), None)
    if not isinstance(media, dict):
        return None
    schema = _resolve_local_ref(doc, media.get("schema"))
    return schema if isinstance(schema, dict) else None


def _extract_success_response(doc: dict[str, Any] | None, operation: dict[str, Any] | None) -> tuple[int, dict[str, Any] | None]:
    if not doc or not operation:
        return 200, None
    responses = operation.get("responses")
    if not isinstance(responses, dict):
        return 200, None

    for code in sorted(responses.keys()):
        code_str = str(code)
        if not (code_str.isdigit() and code_str.startswith("2")):
            continue
        response = _resolve_local_ref(doc, responses.get(code))
        if not isinstance(response, dict):
            return int(code_str), None
        content = response.get("content")
        if not isinstance(content, dict):
            return int(code_str), None
        media = content.get("application/json")
        if not isinstance(media, dict):
            media = next((v for v in content.values() if isinstance(v, dict)), None)
        if not isinstance(media, dict):
            return int(code_str), None
        schema = _resolve_local_ref(doc, media.get("schema"))
        return int(code_str), schema if isinstance(schema, dict) else None
    return 200, None


def _sample_from_schema(doc: dict[str, Any], schema: dict[str, Any] | None, depth: int = 0) -> Any:
    if not schema or depth > 3:
        return {"result": "ok"}
    schema = _resolve_local_ref(doc, schema)
    if not isinstance(schema, dict):
        return {"result": "ok"}

    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        return enum[0]

    schema_type = schema.get("type")
    if not schema_type and isinstance(schema.get("properties"), dict):
        schema_type = "object"
    schema_type = str(schema_type or "object")

    if schema_type == "object":
        properties = schema.get("properties")
        if isinstance(properties, dict) and properties:
            required = set(schema.get("required") or [])
            out: dict[str, Any] = {}
            for name, raw_prop in properties.items():
                if required and name not in required:
                    continue
                prop = _resolve_local_ref(doc, raw_prop)
                if isinstance(prop, dict):
                    out[str(name)] = _sample_from_schema(doc, prop, depth + 1)
            if out:
                return out
        return {"result": "ok"}

    if schema_type == "array":
        items = _resolve_local_ref(doc, schema.get("items"))
        if isinstance(items, dict):
            return [_sample_from_schema(doc, items, depth + 1)]
        return []

    if schema_type in {"integer", "number"}:
        minimum = schema.get("minimum")
        if isinstance(minimum, (int, float)):
            return minimum
        return 1
    if schema_type == "boolean":
        return True
    if schema_type == "string":
        fmt = str(schema.get("format") or "")
        if fmt == "email":
            return "user@example.com"
        min_len = int(schema.get("minLength") or 1)
        return "x" * max(1, min_len)

    return {"result": "ok"}


def _default_value_for_field(name: str, meta: dict[str, Any]) -> Any:
    enum = meta.get("enum")
    if isinstance(enum, list) and enum:
        return enum[0]
    field_type = str(meta.get("type") or "string")
    fmt = str(meta.get("format") or "")
    if field_type in {"integer", "number"}:
        minimum = meta.get("minimum")
        if isinstance(minimum, (int, float)):
            return minimum if minimum >= 0 else 0
        return 1
    if field_type == "boolean":
        return True
    min_len = int(meta.get("minLength") or 1)
    if fmt == "email" or "email" in name.lower():
        return "user@example.com"
    base = name or "value"
    if min_len <= 1:
        return base[: max(1, min_len)]
    return (base + "_" + ("a" * min_len))[:min_len]


def _extract_field_meta(doc: dict[str, Any] | None, schema: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not doc or not schema:
        return {}
    schema = _resolve_local_ref(doc, schema)
    if not isinstance(schema, dict):
        return {}
    props = schema.get("properties")
    if not isinstance(props, dict):
        return {}
    required = set(schema.get("required") or [])
    out: dict[str, dict[str, Any]] = {}
    for field_name, raw_prop in props.items():
        prop = _resolve_local_ref(doc, raw_prop)
        if not isinstance(prop, dict):
            continue
        out[str(field_name)] = {
            "type": prop.get("type", "string"),
            "required": field_name in required,
            "minLength": prop.get("minLength"),
            "maxLength": prop.get("maxLength"),
            "minimum": prop.get("minimum"),
            "maximum": prop.get("maximum"),
            "enum": prop.get("enum"),
            "format": prop.get("format"),
        }
    return out


def _rule_based_test_cases(task: str, swagger_text: str | None, textual_requirements: str | None) -> list[dict[str, Any]]:
    endpoint, method, operation, doc = _extract_primary_operation(swagger_text)
    endpoint_from_task = _extract_endpoint_from_task(task)
    method_from_task = _extract_method_from_task(task)
    if endpoint_from_task:
        endpoint = endpoint_from_task
        selected_method, selected_op = _extract_operation_for_endpoint(doc, endpoint_from_task, method_from_task or method)
        if selected_method:
            method = selected_method
        if selected_op:
            operation = selected_op
    req_text = (textual_requirements or "").lower()
    schema = _extract_request_schema(doc, operation)
    field_meta = _extract_field_meta(doc, schema)
    success_status_code, success_response_schema = _extract_success_response(doc, operation)
    success_body = _sample_from_schema(doc or {}, success_response_schema) if doc else {"result": "ok"}

    if not field_meta:
        field_meta = _infer_fields_from_requirements(textual_requirements)
    if not field_meta:
        field_meta = {
            "payload": {"type": "string", "required": True, "minLength": 1},
        }

    valid_body = {name: _default_value_for_field(name, meta) for name, meta in field_meta.items()}
    cases: list[dict[str, Any]] = []
    next_id = 1

    def add_case(
        title: str,
        case_type: str,
        body: dict[str, Any],
        code: int,
        status: str = "SUCCESS",
        pre: list[dict[str, Any]] | None = None,
    ) -> None:
        nonlocal next_id
        case: dict[str, Any] = {
            "id": f"TC-{next_id:03d}",
            "endpoint": endpoint,
            "method": method,
            "title": title,
            "type": case_type,
            "request": {"body": body},
            "expectedResponse": {"statusCode": code, "status": status},
        }
        if case_type == "positive":
            case["expectedResponse"]["body"] = success_body
        if pre:
            case["preconditions"] = pre
        cases.append(case)
        next_id += 1

    add_case("Create entity with valid data", "positive", dict(valid_body), success_status_code)

    for field_name, meta in field_meta.items():
        if bool(meta.get("required")):
            body = dict(valid_body)
            body.pop(field_name, None)
            add_case(f"Reject request when required field '{field_name}' is missing", "negative", body, 400, "ERROR")
            body = dict(valid_body)
            body[field_name] = None
            add_case(f"Reject request when required field '{field_name}' is null", "negative", body, 400, "ERROR")

    for field_name, meta in field_meta.items():
        min_len = meta.get("minLength")
        max_len = meta.get("maxLength")
        if isinstance(min_len, int):
            body = dict(valid_body)
            body[field_name] = "a" * max(0, min_len - 1)
            add_case(f"Reject '{field_name}' shorter than minimum length", "edge", body, 400, "ERROR")
            body = dict(valid_body)
            body[field_name] = "a" * max(1, min_len)
            add_case(f"Accept '{field_name}' at minimum length", "edge", body, success_status_code)
        if isinstance(max_len, int):
            body = dict(valid_body)
            body[field_name] = "a" * max(1, max_len)
            add_case(f"Accept '{field_name}' at maximum length", "edge", body, success_status_code)
            body = dict(valid_body)
            body[field_name] = "a" * (max_len + 1)
            add_case(f"Reject '{field_name}' longer than maximum length", "edge", body, 400, "ERROR")

        minimum = meta.get("minimum")
        maximum = meta.get("maximum")
        field_type = str(meta.get("type") or "")
        if isinstance(minimum, (int, float)):
            body = dict(valid_body)
            body[field_name] = minimum - 1
            add_case(f"Reject '{field_name}' below minimum value", "edge", body, 400, "ERROR")
            body = dict(valid_body)
            body[field_name] = minimum
            add_case(f"Accept '{field_name}' at minimum value", "edge", body, success_status_code)
            if minimum > 0:
                body = dict(valid_body)
                body[field_name] = 0
                add_case(f"Reject '{field_name}' equal to zero when value must be greater than zero", "negative", body, 400, "ERROR")
        if isinstance(maximum, (int, float)):
            body = dict(valid_body)
            body[field_name] = maximum
            add_case(f"Accept '{field_name}' at maximum value", "edge", body, success_status_code)
            body = dict(valid_body)
            body[field_name] = maximum + 1
            add_case(f"Reject '{field_name}' above maximum value", "edge", body, 400, "ERROR")

        decimal_places = meta.get("decimal_places")
        if field_type == "number" and isinstance(decimal_places, int) and decimal_places >= 0:
            min_num = minimum if isinstance(minimum, (int, float)) else 1.0
            step = 10 ** (-decimal_places) if decimal_places > 0 else 1
            fine_step = 10 ** (-(decimal_places + 1))
            valid_decimal = round(float(min_num) + step, decimal_places)
            invalid_decimal = valid_decimal + fine_step

            body = dict(valid_body)
            body[field_name] = valid_decimal
            add_case(
                f"Accept '{field_name}' with up to {decimal_places} decimal places",
                "edge",
                body,
                success_status_code,
            )
            body = dict(valid_body)
            body[field_name] = invalid_decimal
            add_case(
                f"Reject '{field_name}' with more than {decimal_places} decimal places",
                "negative",
                body,
                400,
                "ERROR",
            )

        if field_type in {"number", "integer"}:
            body = dict(valid_body)
            body[field_name] = "abc"
            add_case(f"Reject '{field_name}' with non-numeric value", "negative", body, 400, "ERROR")

        enum_values = meta.get("enum")
        if isinstance(enum_values, list) and enum_values:
            body = dict(valid_body)
            body[field_name] = "__invalid_enum__"
            add_case(f"Reject '{field_name}' with unsupported enum value", "negative", body, 400, "ERROR")

        fmt = str(meta.get("format") or "")
        if fmt == "email" or (field_name.lower() == "email" and "email" in req_text):
            body = dict(valid_body)
            body[field_name] = "invalid-email"
            add_case(f"Reject '{field_name}' with invalid email format", "negative", body, 400, "ERROR")
            body = dict(valid_body)
            body[field_name] = "a@.com"
            add_case(f"Reject '{field_name}' with malformed domain", "negative", body, 400, "ERROR")

    if "unique" in req_text:
        unique_field = next((f for f in field_meta if "email" in f.lower()), None)
        if unique_field:
            body = dict(valid_body)
            pre_setup_value = str(valid_body.get(unique_field, "user@example.com"))
            body[unique_field] = pre_setup_value
            add_case(
                f"Reject duplicate value for '{unique_field}'",
                "negative",
                body,
                409,
                "ERROR",
                pre=[
                    {
                        "id": "PC-001",
                        "title": f"Entity with same '{unique_field}' already exists",
                        "request": {"action": f"Create/setup entity with {unique_field}={pre_setup_value}"},
                        "expectedResponse": {"statusCode": 201, "status": "CREATED"},
                    }
                ],
            )

    if "must refer to an existing user" in req_text:
        id_field = next((f for f in field_meta if f.lower() in {"userid", "user_id"}), None)
        if id_field:
            body = dict(valid_body)
            body[id_field] = "non-existing-user"
            add_case(f"Reject non-existing user in '{id_field}'", "negative", body, 404, "ERROR")

    dedup: list[dict[str, Any]] = []
    seen = set()
    for c in cases:
        sig = (c["title"], json.dumps(c["request"], sort_keys=True, ensure_ascii=False), c["expectedResponse"]["statusCode"])
        if sig in seen:
            continue
        seen.add(sig)
        dedup.append(c)
    for idx, c in enumerate(dedup, start=1):
        c["id"] = f"TC-{idx:03d}"

    if len(dedup) < 6:
        return _fallback_test_case(task)
    return dedup


def _extract_swagger_endpoints(swagger_text: str | None) -> set[str]:
    if not swagger_text:
        return set()
    endpoints = set(re.findall(r'"/[^"]*"', swagger_text))
    return {ep.strip('"') for ep in endpoints if ep.startswith('"/')}


def _get_request_field(case: dict[str, Any], field: str) -> Any:
    req = case.get("request", {})
    if isinstance(req, dict):
        if field in req:
            return req.get(field)
        body = req.get("body")
        if isinstance(body, dict):
            return body.get(field)
    return None


def _contains_invalid_email(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return "@" not in value or value.endswith("@") or value.startswith("@") or ".." in value or ".@" in value


async def _repair_non_json_cases_output(
    deps: NodeDeps,
    raw_output: str,
) -> list[dict[str, Any]] | None:
    if not deps.answer_generator or not deps.answer_generator.is_enabled:
        return None
    try:
        prompt = build_testcase_json_repair_prompt(raw_output)
        repaired = await deps.answer_generator.generate_from_prompt(prompt)
        return _extract_json_array(repaired)
    except Exception:
        return None


async def _force_json_retry_cases_output(
    deps: NodeDeps,
    task: str,
    context: str,
) -> tuple[list[dict[str, Any]] | None, str | None]:
    if not deps.answer_generator or not deps.answer_generator.is_enabled:
        return None, None
    try:
        compact_prompt = build_testcase_generation_prompt_compact(task=task, context=context[:4000])
        raw = await deps.answer_generator.generate_from_prompt(compact_prompt)
        parsed = _extract_json_array(raw)
        if parsed is not None and len(parsed) > 0:
            return parsed, raw
        repaired = await _repair_non_json_cases_output(deps, raw)
        if repaired is not None and len(repaired) > 0:
            return repaired, raw
        return None, raw
    except Exception:
        return None, None


def _check_coverage(
    cases: list[dict[str, Any]],
    swagger_text: str | None,
    textual_requirements: str | None = None,
) -> list[str]:
    issues: list[str] = []
    if len(cases) < 6:
        issues.append("Too few test cases (<6)")

    type_counts = {"positive": 0, "negative": 0, "edge": 0}
    for c in cases:
        t = str(c.get("type", "")).lower()
        if t in type_counts:
            type_counts[t] += 1

    for t in ("positive", "negative", "edge"):
        if type_counts[t] == 0:
            issues.append(f"Missing {t} test cases")

    if type_counts["edge"] < 2:
        issues.append("Not enough edge test cases (<2)")

    required_keys = {"id", "endpoint", "method", "title", "type", "request", "expectedResponse"}
    for idx, c in enumerate(cases, start=1):
        missing = [k for k in required_keys if k not in c]
        if missing:
            issues.append(f"Case #{idx} missing keys: {', '.join(missing)}")
        preconditions = c.get("preconditions")
        if preconditions is not None:
            if not isinstance(preconditions, list):
                issues.append(f"Case #{idx} preconditions must be list when provided")
            elif not preconditions:
                issues.append(f"Case #{idx} preconditions must not be empty when provided")
            else:
                for pidx, p in enumerate(preconditions, start=1):
                    if not isinstance(p, dict):
                        issues.append(f"Case #{idx} precondition #{pidx} must be object, not string")
                        continue
                    for key in ("id", "title", "request", "expectedResponse"):
                        if key not in p:
                            issues.append(f"Case #{idx} precondition #{pidx} missing key: {key}")
        resp = c.get("expectedResponse", {})
        if not isinstance(resp, dict) or "statusCode" not in resp:
            issues.append(f"Case #{idx} missing expectedResponse.statusCode")
        if str(c.get("type", "")).lower() == "positive":
            body = resp.get("body") if isinstance(resp, dict) else None
            if body is None:
                issues.append(f"Case #{idx} positive case must include expectedResponse.body")

        title = str(c.get("title", "")).lower()
        forbidden_tokens = ("[bva]", "[ep]", "bva", "equivalence", "boundary", "equivalent partition")
        if any(token in title for token in forbidden_tokens):
            issues.append(f"Case #{idx} title must not contain testing methodology names")

    swagger_endpoints = _extract_swagger_endpoints(swagger_text)
    if swagger_endpoints:
        case_endpoints = {str(c.get("endpoint", "")) for c in cases}
        uncovered = sorted(ep for ep in swagger_endpoints if ep not in case_endpoints)
        if uncovered:
            issues.append(f"Uncovered swagger endpoints: {', '.join(uncovered[:8])}")

    req_text = (textual_requirements or "").lower()
    if "name" in req_text and ("1–100" in req_text or "1-100" in req_text or "1 to 100" in req_text):
        name_lengths = []
        for c in cases:
            name_val = _get_request_field(c, "name")
            if isinstance(name_val, str):
                name_lengths.append(len(name_val))
        has_min = 1 in name_lengths
        has_max = 100 in name_lengths
        has_below = any(x == 0 for x in name_lengths)
        has_above = any(x > 100 for x in name_lengths)
        if not (has_min and has_max and has_below and has_above):
            issues.append("Missing BVA coverage for name length (need min-1, min, max, max+1)")

    if "email" in req_text and "format" in req_text:
        has_valid_email = False
        has_invalid_email = False
        for c in cases:
            email_val = _get_request_field(c, "email")
            if isinstance(email_val, str):
                if _contains_invalid_email(email_val):
                    has_invalid_email = True
                else:
                    has_valid_email = True
        if not has_valid_email or not has_invalid_email:
            issues.append("Missing EP coverage for email format (valid + invalid classes)")

    if "email" in req_text and "unique" in req_text:
        has_unique_conflict = False
        for c in cases:
            title = str(c.get("title", "")).lower()
            expected = c.get("expectedResponse", {})
            status_code = expected.get("statusCode") if isinstance(expected, dict) else None
            if "duplicate" in title or "non-unique" in title or status_code == 409:
                has_unique_conflict = True
                break
        if not has_unique_conflict:
            issues.append("Missing unique constraint negative case for email (duplicate/409)")

    return sorted(set(issues))


def make_nodes(deps: NodeDeps):
    async def input_node(state: GraphState, config=None) -> GraphState:
        logger.info("qa.compose.start task=%s", str(state.get("task", ""))[:120])
        return {
            "flags": [],
            "debug": {},
            "needs_refine": False,
            "confidence": 0.0,
            "critic_feedback": "",
            "iteration": 0,
            "max_iterations": 2,
            "test_cases": [],
            "llm_hard_fail": False,
        }

    async def build_context_node(state: GraphState, config=None) -> GraphState:
        context = build_unified_context(
            swagger=state.get("swagger"),
            textual_requirements=state.get("textual_requirements"),
        )
        debug = state.get("debug") or {}
        debug["context_preview"] = context[:1200]
        return {"unified_context": context, "debug": debug}

    async def compose_node(state: GraphState, config=None) -> GraphState:
        task = state["task"]
        context = state.get("unified_context", "")
        flags = state.get("flags") or []
        debug = state.get("debug") or {}
        llm_mode = str(state.get("llm_mode") or "prefer").lower()
        deterministic = _rule_based_test_cases(task, state.get("swagger"), state.get("textual_requirements"))

        if deps.answer_generator and deps.answer_generator.is_enabled:
            try:
                prompt = build_testcase_generation_prompt(task=task, context=context)
                draft = await deps.answer_generator.generate_from_prompt(prompt)
                debug["llm_compose_raw_preview"] = _preview_text(draft)
                parsed = _extract_json_array(draft)
                if parsed is not None and len(parsed) > 0:
                    parsed = _normalize_test_cases(parsed)
                    logger.info("qa.compose.source=llm_only llm_cases=%d", len(parsed))
                    debug["generation_source"] = "llm"
                    debug["llm_case_count"] = len(parsed)
                    return {"test_cases": parsed, "draft_text": draft, "debug": debug}
                repaired = await _repair_non_json_cases_output(deps, draft)
                if repaired is not None and len(repaired) > 0:
                    repaired = _normalize_test_cases(repaired)
                    logger.info("qa.compose.source=llm_repaired cases=%d", len(repaired))
                    debug["generation_source"] = "llm_repaired"
                    debug["llm_case_count"] = len(repaired)
                    flags = [*flags, "llm_json_repaired"]
                    return {"test_cases": repaired, "draft_text": draft, "debug": debug, "flags": flags}
                forced, forced_raw = await _force_json_retry_cases_output(deps, task=task, context=context)
                if forced_raw:
                    debug["llm_compose_force_retry_raw_preview"] = _preview_text(forced_raw)
                if forced is not None and len(forced) > 0:
                    forced = _normalize_test_cases(forced)
                    logger.info("qa.compose.source=llm_force_retry cases=%d", len(forced))
                    debug["generation_source"] = "llm_force_retry"
                    debug["llm_case_count"] = len(forced)
                    flags = [*flags, "llm_force_json_retry"]
                    return {"test_cases": forced, "draft_text": draft, "debug": debug, "flags": flags}
                flags = [*flags, "llm_non_json_output"]
                logger.warning("qa.compose.llm_non_json_output")
                if llm_mode == "require":
                    debug["llm_failure_reason"] = "llm_non_json_output"
                    return {"flags": flags, "debug": debug, "llm_hard_fail": True, "test_cases": []}
            except Exception as exc:
                if _is_length_limit_error(exc):
                    logger.warning("qa.compose.llm_length_limit_retry")
                    flags = [*flags, "llm_length_limit_retry"]
                    compact_context = context[:6000]
                    try:
                        compact_prompt = build_testcase_generation_prompt_compact(task=task, context=compact_context)
                        draft = await deps.answer_generator.generate_from_prompt(compact_prompt)
                        debug["llm_compose_retry_raw_preview"] = _preview_text(draft)
                        parsed = _extract_json_array(draft)
                        if parsed is None or len(parsed) == 0:
                            repaired = await _repair_non_json_cases_output(deps, draft)
                            parsed = repaired if repaired else None
                        if parsed is not None and len(parsed) > 0:
                            parsed = _normalize_test_cases(parsed)
                            logger.info("qa.compose.source=llm_retry_compact_context llm_cases=%d", len(parsed))
                            debug["generation_source"] = "llm_retry_compact_context"
                            debug["llm_case_count"] = len(parsed)
                            return {"test_cases": parsed, "draft_text": draft, "debug": debug, "flags": flags}
                    except Exception as retry_exc:
                        flags = [*flags, f"llm_retry_error:{retry_exc}"]
                        logger.exception("qa.compose.llm_retry_error")

                flags = [*flags, f"llm_error:{exc}"]
                logger.exception("qa.compose.llm_error")
                if llm_mode == "require":
                    debug["llm_failure_reason"] = f"llm_error:{exc}"
                    return {"flags": flags, "debug": debug, "llm_hard_fail": True, "test_cases": []}

        if deps.answer_generator and not deps.answer_generator.is_enabled and deps.answer_generator.disabled_reason:
            flags = [*flags, f"llm_disabled:{deps.answer_generator.disabled_reason}"]
            logger.info("qa.compose.llm_disabled reason=%s", deps.answer_generator.disabled_reason)
            if llm_mode == "require":
                debug["llm_failure_reason"] = f"llm_disabled:{deps.answer_generator.disabled_reason}"
                return {"flags": flags, "debug": debug, "llm_hard_fail": True, "test_cases": []}

        flags = [*flags, "deterministic_fallback_used"]
        logger.info("qa.compose.source=deterministic_fallback cases=%d", len(deterministic))
        debug["generation_source"] = "deterministic_fallback"
        debug["deterministic_case_count"] = len(deterministic)
        return {
            "test_cases": deterministic,
            "draft_text": json.dumps(deterministic, ensure_ascii=False),
            "flags": flags,
            "debug": debug,
        }

    async def critic_node(state: GraphState, config=None) -> GraphState:
        cases = state.get("test_cases") or []
        context = state.get("unified_context", "")
        task = state["task"]
        flags = state.get("flags") or []
        debug = state.get("debug") or {}
        local_issues = _check_coverage(cases, state.get("swagger"), state.get("textual_requirements"))

        feedback = {
            "needs_refine": len(local_issues) > 0,
            "confidence": 0.35 if local_issues else 0.7,
            "issues": local_issues,
        }

        if deps.answer_generator and deps.answer_generator.is_enabled:
            try:
                draft_json = json.dumps(cases, ensure_ascii=False)
                prompt = build_testcase_critic_prompt(task=task, context=context, draft_json=draft_json)
                raw = await deps.answer_generator.generate_from_prompt(prompt)
                debug["llm_critic_raw_preview"] = _preview_text(raw)
                parsed = _extract_json_object(raw)
                if parsed:
                    llm_issues = [str(x) for x in (parsed.get("issues") or [])]
                    combined = _prioritize_issues(local_issues + llm_issues, limit=12)
                    feedback = {
                        "needs_refine": bool(parsed.get("needs_refine")) or len(local_issues) > 0,
                        "confidence": float(parsed.get("confidence", 0.0) or 0.0),
                        "issues": combined,
                    }
            except Exception as exc:
                flags = [*flags, f"critic_error:{exc}"]

        issues = _prioritize_issues([str(x) for x in (feedback.get("issues") or [])], limit=12)
        critic_feedback = "\n".join(["Issues:", *[f"- {x}" for x in issues]])

        debug["critic"] = {
            "needs_refine": bool(feedback.get("needs_refine")),
            "confidence": float(feedback.get("confidence", 0.0) or 0.0),
            "issues_count": len(issues),
        }
        logger.info(
            "qa.critic needs_refine=%s issues=%d confidence=%.2f cases=%d",
            bool(feedback.get("needs_refine")),
            len(issues),
            float(feedback.get("confidence", 0.0) or 0.0),
            len(cases),
        )

        return {
            "needs_refine": bool(feedback.get("needs_refine")),
            "confidence": float(feedback.get("confidence", 0.0) or 0.0),
            "critic_feedback": critic_feedback,
            "flags": flags,
            "debug": debug,
        }

    async def refine_node(state: GraphState, config=None) -> GraphState:
        iteration = int(state.get("iteration", 0)) + 1
        flags = state.get("flags") or []
        debug = state.get("debug") or {}
        logger.info("qa.refine.start iteration=%d", iteration)

        if deps.answer_generator and deps.answer_generator.is_enabled:
            try:
                draft_json = json.dumps(state.get("test_cases") or [], ensure_ascii=False)
                prompt = build_testcase_refine_prompt(
                    task=state["task"],
                    context=state.get("unified_context", ""),
                    draft_json=draft_json,
                    critic_feedback=state.get("critic_feedback", ""),
                )
                improved = await deps.answer_generator.generate_from_prompt(prompt)
                debug["llm_refine_raw_preview"] = _preview_text(improved)
                parsed = _extract_json_array(improved)
                if parsed is not None and len(parsed) > 0:
                    parsed = _normalize_test_cases(parsed)
                    logger.info("qa.refine.result iteration=%d source=llm cases=%d", iteration, len(parsed))
                    return {
                        "test_cases": parsed,
                        "draft_text": improved,
                        "iteration": iteration,
                        "needs_refine": False,
                        "debug": debug,
                    }
                repaired = await _repair_non_json_cases_output(deps, improved)
                if repaired is not None and len(repaired) > 0:
                    repaired = _normalize_test_cases(repaired)
                    flags = [*flags, "refine_json_repaired"]
                    logger.info("qa.refine.result iteration=%d source=llm_repaired cases=%d", iteration, len(repaired))
                    return {
                        "test_cases": repaired,
                        "draft_text": improved,
                        "iteration": iteration,
                        "needs_refine": False,
                        "flags": flags,
                    }
                flags = [*flags, "refine_non_json_output"]
                logger.warning("qa.refine.non_json_output iteration=%d", iteration)
            except Exception as exc:
                if _is_length_limit_error(exc):
                    logger.warning("qa.refine.length_limit_retry iteration=%d", iteration)
                    flags = [*flags, "refine_length_limit_retry"]
                    try:
                        compact_context = str(state.get("unified_context", ""))[:6000]
                        draft_json = json.dumps(state.get("test_cases") or [], ensure_ascii=False)
                        compact_prompt = (
                            "Improve JSON test cases according to critic feedback. Return JSON ONLY.\\n"
                            "Keep/fix cases to ensure positive+negative+edge coverage and parameter coverage.\\n\\n"
                            f"Task:\\n{state['task']}\\n\\n"
                            f"Context:\\n{compact_context[:4000]}\\n\\n"
                            f"Draft JSON:\\n{draft_json[:6000]}\\n\\n"
                            f"Critic:\\n{str(state.get('critic_feedback', ''))[:3000]}"
                        )
                        improved = await deps.answer_generator.generate_from_prompt(compact_prompt)
                        debug["llm_refine_retry_raw_preview"] = _preview_text(improved)
                        parsed = _extract_json_array(improved)
                        if parsed is None or len(parsed) == 0:
                            repaired = await _repair_non_json_cases_output(deps, improved)
                            parsed = repaired if repaired else None
                        if parsed is not None and len(parsed) > 0:
                            parsed = _normalize_test_cases(parsed)
                            logger.info("qa.refine.result iteration=%d source=llm_retry_compact_context cases=%d", iteration, len(parsed))
                            return {
                                "test_cases": parsed,
                                "draft_text": improved,
                                "iteration": iteration,
                                "needs_refine": False,
                                "flags": flags,
                                "debug": debug,
                            }
                    except Exception as retry_exc:
                        flags = [*flags, f"refine_retry_error:{retry_exc}"]
                        logger.exception("qa.refine.retry_error iteration=%d", iteration)

                flags = [*flags, f"refine_error:{exc}"]
                logger.exception("qa.refine.error iteration=%d", iteration)

        logger.info("qa.refine.result iteration=%d source=unchanged", iteration)
        return {"iteration": iteration, "needs_refine": False, "flags": flags, "debug": debug}

    async def finalize_node(state: GraphState, config=None) -> GraphState:
        cases = state.get("test_cases") or []
        debug = state.get("debug") or {}
        if not cases:
            cases = _fallback_test_case(state["task"])
            logger.warning("qa.finalize.empty_cases_using_fallback")
        debug["final_case_count"] = len(cases)
        logger.info("qa.finalize.done cases=%d", len(cases))
        return {"test_cases": cases, "debug": debug}

    return {
        "input": input_node,
        "build_context": build_context_node,
        "compose": compose_node,
        "critic": critic_node,
        "refine": refine_node,
        "finalize": finalize_node,
    }
