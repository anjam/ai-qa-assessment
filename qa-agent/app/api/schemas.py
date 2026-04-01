from typing import Any
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class QaRunRequest(BaseModel):
    swagger: str | None = None
    swagger_url: str | None = None
    textual_requirements: str | None = None
    task: str
    llm_mode: Literal["prefer", "require"] = "prefer"


class QaRunResponse(BaseModel):
    test_cases: list[dict] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    debug: dict | None = None


class AllureAnalyzeRequest(BaseModel):
    allure_results: Any | None = None
    allure_url: str | None = None
    allure_path: str | None = None
    task: str | None = None

    @model_validator(mode="after")
    def validate_source(self) -> "AllureAnalyzeRequest":
        set_sources = sum(
            [
                1 if self.allure_results is not None else 0,
                1 if self.allure_url else 0,
                1 if self.allure_path else 0,
            ]
        )
        if set_sources != 1:
            raise ValueError("Provide exactly one source: allure_results or allure_url or allure_path.")
        return self


class AllureAnalyzeResponse(BaseModel):
    analysis: str
    statistics: dict[str, int]
    failed_tests: list[dict] = Field(default_factory=list)
    flaky_tests: list[dict] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    debug: dict | None = None
