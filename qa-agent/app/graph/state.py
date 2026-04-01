from typing import Any, TypedDict


class GraphState(TypedDict, total=False):
    swagger: str
    textual_requirements: str
    task: str
    llm_mode: str

    unified_context: str

    test_cases: list[dict[str, Any]]
    draft_text: str

    flags: list[str]
    debug: dict[str, Any]

    critic_feedback: str
    needs_refine: bool
    confidence: float
    iteration: int
    max_iterations: int
    llm_hard_fail: bool
