from __future__ import annotations

import json
from typing import Any


def parse_allure_input(raw: Any) -> list[dict[str, Any]]:
    """Normalize allure input into a list of test-case-like dicts."""
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw:
            return []
        raw = json.loads(raw)

    if isinstance(raw, dict):
        # Common wrappers
        if isinstance(raw.get("testCases"), list):
            return [x for x in raw["testCases"] if isinstance(x, dict)]
        if isinstance(raw.get("results"), list):
            return [x for x in raw["results"] if isinstance(x, dict)]
        # Single test case fallback
        if raw.get("status") or raw.get("name"):
            return [raw]
        return []

    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]

    return []


def _status(test: dict[str, Any]) -> str:
    return str(test.get("status", "unknown")).lower()


def _name(test: dict[str, Any]) -> str:
    return str(test.get("name") or test.get("fullName") or test.get("testCaseName") or "unknown_test")


def _details(test: dict[str, Any]) -> dict[str, Any]:
    details = test.get("statusDetails")
    return details if isinstance(details, dict) else {}


def analyze_allure_results(raw: Any) -> dict[str, Any]:
    tests = parse_allure_input(raw)

    stats = {
        "total": len(tests),
        "passed": 0,
        "failed": 0,
        "broken": 0,
        "skipped": 0,
        "unknown": 0,
        "flaky": 0,
    }

    failed_tests: list[dict[str, Any]] = []
    flaky_tests: list[dict[str, Any]] = []

    for t in tests:
        s = _status(t)
        if s in stats:
            stats[s] += 1
        else:
            stats["unknown"] += 1

        details = _details(t)
        if s in {"failed", "broken"}:
            failed_tests.append(
                {
                    "name": _name(t),
                    "status": s,
                    "message": str(details.get("message") or ""),
                    "trace": str(details.get("trace") or "")[:800],
                }
            )

        is_flaky = bool(details.get("flaky"))
        if is_flaky:
            stats["flaky"] += 1
            flaky_tests.append(
                {
                    "name": _name(t),
                    "status": s,
                    "message": str(details.get("message") or ""),
                }
            )

    recommendations: list[str] = []
    if stats["failed"] + stats["broken"] > 0:
        recommendations.append("Prioritize failed/broken tests and group by root cause from statusDetails.message.")
    if stats["flaky"] > 0:
        recommendations.append("Quarantine flaky tests and add retry diagnostics (network timing, test data isolation, race conditions).")
    if stats["skipped"] > 0:
        recommendations.append("Review skipped tests and restore critical coverage in CI gating.")
    if stats["total"] == 0:
        recommendations.append("No test cases were parsed from input. Verify allure JSON payload shape.")

    summary = (
        f"Allure summary: total={stats['total']}, passed={stats['passed']}, failed={stats['failed']}, "
        f"broken={stats['broken']}, skipped={stats['skipped']}, flaky={stats['flaky']}"
    )

    return {
        "summary": summary,
        "statistics": stats,
        "failed_tests": failed_tests[:20],
        "flaky_tests": flaky_tests[:20],
        "recommendations": recommendations,
        "parsed_tests": tests,
    }
