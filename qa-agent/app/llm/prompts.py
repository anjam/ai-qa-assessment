from __future__ import annotations


def build_testcase_generation_prompt(task: str, context: str) -> str:
    return (
    "You are a Senior QA engineer. Output: JSON object ONLY. No markdown, no text outside JSON.\n\n"

    "PROCESS (silent):\n"
    "1. Build coverage matrix: all request fields + all textual rules + all response codes.\n"
    "2. Plan ≥1 test per matrix row.\n"
    "3. Generate tests.\n"
    "4. Run quality gate — add missing cases before output.\n\n"

    "OUTPUT FORMAT:\n"
    "{\"test_cases\":[{\"id\":\"TC-001\",\"endpoint\":\"/users\",\"method\":\"POST\",\"title\":\"...\","
    "\"type\":\"positive|negative|edge\","
    "\"request\":{\"body\":{...}},"
    "\"expectedResponse\":{\"statusCode\":201,\"body\":{\"userId\":\"$NOT_NULL$\",...}}}]}\n\n"

    "Positive cases: expectedResponse MUST have body.\n"
    "Negative/edge cases: expectedResponse body = {\"error\":{\"message\":\"$NOT_NULL$\"}} or omit.\n"
    "Preconditions (only when truly needed): [{\"id\":\"PC-001\",\"title\":\"...\","
    "\"request\":{\"body\":{...}},\"expectedResponse\":{\"statusCode\":201}}]\n"
    "Use $NOT_NULL$ when value is unknown but must be present.\n\n"

    "COVERAGE RULES (mandatory):\n"
    "required field        → missing-field case (4xx)\n"
    "string minLen/maxLen  → len-1, len, mid, maxLen, maxLen+1\n"
    "number > 0            → 0.01 ✓, 0 ✗, -1 ✗, non-numeric string ✗\n"
    "decimal precision 2dp → valid ✓, 3dp ✗\n"
    "enum                  → each valid value ✓, one unsupported ✗\n"
    "email format          → valid ✓, no-@ ✗, no-domain ✗, spaces ✗\n"
    "unique field          → duplicate → 409\n"
    "limit/threshold       → limit-1 ✓, limit ✓, limit+1 ✗\n"
    "A ≠ B constraint      → self-reference violation ✗\n"
    "state-dependent       → boundary state cases\n"
    "each textual rule     → ≥1 test case\n"
    "each Swagger 4xx/5xx  → ≥1 test case\n\n"

    "MINIMUMS:\n"
    "≥1 positive per endpoint | ≥1 negative per required field | ≥1 negative per business rule\n"
    "≥2 edge cases per constrained field | total ≥ max(15, matrix_rows)\n\n"

    "TITLES: domain-specific. No methodology names (BVA/EP/Boundary).\n\n"

    "QUALITY GATE (fix before output):\n"
    "[ ] each request field has ≥1 negative case\n"
    "[ ] each textual rule is covered\n"
    "[ ] each Swagger response code appears in expectedResponse\n"
    "[ ] each constrained field has boundary cases\n"
    "[ ] total ≥ max(15, matrix_rows)\n"
    "[ ] all positive cases have expectedResponse.body\n"
    f"User task:\\n{task}\\n\\n"
    f"Requirements context:\\n{context[:18000]}"
    )


def build_testcase_critic_prompt(task: str, context: str, draft_json: str) -> str:
    return (
        "You are a QA test-design critic. Evaluate the draft test cases.\\n"
        "Return ONLY a JSON object:\\n"
        "{\"needs_refine\": bool, \"confidence\": number, \"issues\": [str, ...]}\\n"
        "Return at most 12 issues, sorted by impact (highest first).\\n"
        "Check:\\n"
        "- test case structure validity\\n"
        "- preconditions only where setup is truly required\\n"
        "- if preconditions exist: array of objects, not strings\\n"
        "- relevance to the task\\n"
        "- positive/negative/edge coverage where applicable\\n"
        "- endpoint/method correctness against Swagger\\n"
        "- all request parameters are covered by test cases\\n"
        "- all explicit conditions from textual_requirements are covered\\n"
        "- numeric constraints are covered with valid/zero/negative/type-invalid cases where applicable\\n"
        "- decimal precision constraints are covered with valid and invalid precision\\n"
        "- presence of BVA/EP for field constraints\\n"
        "- expectedResponse.body in every positive case\\n"
        "- absence of test design methodology names in title\\n"
        "- presence of min-1/min/mid/max/max+1 for ranges\\n"
        "- valid/invalid classes for formats and unique constraints\\n\\n"
        f"task:\\n{task}\\n\\n"
        f"context:\\n{context[:18000]}\\n\\n"
        f"draft_json:\\n{draft_json[:18000]}"
    )


def build_testcase_refine_prompt(task: str, context: str, draft_json: str, critic_feedback: str) -> str:
    return (
        "You are a senior QA engineer. Improve the draft test cases based on critic feedback.\n"
    "Return ONLY a JSON object in this exact format: {\"test_cases\":[...]}.\n"
    "No markdown, no explanation, no extra text.\n\n"

    "## Process (do not print)\n"
    "  1. Read every item in critic_feedback — each is a mandatory fix.\n"
    "  2. Cross-check existing cases against:\n"
    "       - all fields in the Swagger request schema\n"
    "       - all rules in textual_requirements\n"
    "       - all response codes in Swagger\n"
    "  3. Add new cases or fix incorrect ones for each gap found.\n"
    "  4. Pass the quality gate before returning.\n\n"

    "## Rules\n"
    "  - NEVER remove or modify already valid cases — only add or fix.\n"
    "  - Continue the existing ID sequence (last TC-009 → new from TC-010).\n"
    "  - For each constrained field, ensure:\n"
    "      * required     → missing-field case\n"
    "      * number > 0   → 0.01 (valid), 0 (invalid), -1 (invalid)\n"
    "      * decimal (2p) → valid precision, 3-decimal case\n"
    "      * string len   → min-1, min, max, max+1\n"
    "      * enum         → each valid value + one unsupported\n"
    "      * email        → valid, missing @, missing domain, with spaces\n"
    "      * unique       → duplicate → 409\n"
    "      * threshold    → limit-1, limit, limit+1\n"
    "      * A ≠ B rule   → self-reference violation case\n"
    "  - Positive cases must include expectedResponse.body.\n"
    "  - Negative/edge cases must include a realistic 4xx statusCode.\n"
    "  - Titles must be domain-specific; no methodology names (BVA, EP, Boundary).\n\n"

    "## Quality gate (mandatory before output)\n"
    "  [ ] Every critic_feedback gap is addressed\n"
    "  [ ] Every request field has at least one negative case\n"
    "  [ ] Every explicit rule from textual_requirements is covered\n"
    "  [ ] Every Swagger response code appears in at least one expectedResponse\n"
    "  [ ] All positive cases have expectedResponse.body\n"
    "Return the final merged object only after all gates pass.\n"
        f"task:\\n{task}\\n\\n"
        f"context:\\n{context[:18000]}\\n\\n"
        f"draft_json:\\n{draft_json[:18000]}\\n\\n"
        f"critic_feedback:\\n{critic_feedback[:6000]}"
    )


def build_allure_analysis_prompt(task: str | None, analysis_payload: str) -> str:
    return (
        "You are a QA lead reviewing automated test results from Allure.\n"
    "Be direct, specific, and concise. No filler phrases.\n"
    "Base every claim on data from the results — no assumptions.\n\n"

    "## Process (do not print)\n"
    "  1. Calculate: total / passed / failed / skipped / flaky counts and pass rate.\n"
    "  2. Group failures by root cause (not by test name).\n"
    "  3. Identify which features/endpoints are affected.\n"
    "  4. Assess release risk based on failure severity and affected areas.\n\n"

    "## Response format\n\n"

    "### 1. Quality Summary\n"
    "One paragraph. Include: pass rate, number of failures, affected areas.\n"
    "Use a verdict: ✅ Ready to release / ⚠️ Conditional / ❌ Not ready.\n\n"

    "### 2. Root Causes\n"
    "List only — ranked by impact. Format:\n"
    "  #1 <root cause> — <N> tests affected — <impacted feature>\n\n"

    "### 3. Release Risks\n"
    "List only — per risk area. Format:\n"
    "  [CRITICAL|HIGH|MEDIUM] <risk description>\n\n"

    "### 4. Action Plan (next 24h)\n"
    "Numbered list. Each item: owner role + concrete action + expected outcome.\n"
    "  1. <Dev/QA/PM> — <action> → <outcome>\n\n"

    "### 5. Test Strategy Gaps\n"
    "List only — gaps revealed by this run that are not currently covered.\n"
    "Skip if no gaps found.\n"
        f"Additional task context: {task or 'N/A'}\\n\\n"
        f"Allure analysis payload:\\n{analysis_payload[:20000]}"
    )


def build_testcase_json_repair_prompt(raw_output: str) -> str:
    return (
        "Convert the input into valid JSON ONLY.\\n"
        "Output format must be exactly one JSON object with key 'test_cases'.\\n"
        "Schema:\\n"
        "{\"test_cases\":[{\"id\":\"TC-001\",\"endpoint\":\"...\",\"method\":\"POST\",\"title\":\"...\",\"type\":\"positive|negative|edge\",\"request\":{},\"expectedResponse\":{\"statusCode\":200}}]}\\n"
        "Rules:\\n"
        "- Do not add markdown, comments, or explanations.\\n"
        "- Keep the original meaning; only fix formatting/structure issues.\\n"
        "- If input has no usable cases, return {\"test_cases\": []}.\\n\\n"
        f"Input:\\n{raw_output[:20000]}"
    )


def build_testcase_generation_prompt_compact(task: str, context: str) -> str:
    return (
        "Generate API test cases as JSON ONLY.\\n"
        "Output schema: {\"test_cases\":[{id, endpoint, method, title, type, request, expectedResponse}]}\\n"
        "Requirements:\\n"
        "- Cover all request parameters from Swagger.\\n"
        "- Cover all explicit textual requirements.\\n"
        "- Include positive, negative, and edge cases.\\n"
        "- For required fields: missing and null cases.\\n"
        "- For numeric constraints (>0, ranges, precision): valid + invalid values.\\n"
        "- For enum/format/unique: valid + invalid cases.\\n"
        "- Keep response concise and valid JSON.\\n\\n"
        f"Task:\\n{task}\\n\\n"
        f"Context:\\n{context[:5000]}"
    )
