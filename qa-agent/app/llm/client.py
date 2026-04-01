from __future__ import annotations

from dataclasses import dataclass

@dataclass
class LLMSettings:
    provider: str = "openai"
    model: str = "gpt-4o-mini"
    temperature: float = 0.0
    max_tokens: int = 1200
    api_key: str | None = None


class QAAnswerGenerator:
    def __init__(self, settings: LLMSettings) -> None:
        self.settings = settings
        self._llm = None
        self._llm_relaxed = None
        self._disabled_reason: str | None = None
        self._init_llm()

    @property
    def is_enabled(self) -> bool:
        return self._llm is not None

    @property
    def disabled_reason(self) -> str | None:
        return self._disabled_reason

    def _init_llm(self) -> None:
        if self.settings.provider.lower() != "openai":
            self._disabled_reason = f"unsupported_provider:{self.settings.provider}"
            return

        if not self.settings.api_key:
            self._disabled_reason = "missing_openai_api_key"
            return

        try:
            from langchain_openai import ChatOpenAI
        except Exception:
            self._disabled_reason = "missing_dependency:langchain-openai"
            return

        # Strict JSON model (preferred).
        try:
            self._llm = ChatOpenAI(
                model=self.settings.model,
                temperature=self.settings.temperature,
                api_key=self.settings.api_key,
                max_tokens=self.settings.max_tokens,
                max_completion_tokens=self.settings.max_tokens,
                model_kwargs={
                    "response_format": {"type": "json_object"},
                },
            )
        except Exception:
            self._llm = ChatOpenAI(
                model=self.settings.model,
                temperature=self.settings.temperature,
                api_key=self.settings.api_key,
                max_tokens=self.settings.max_tokens,
                max_completion_tokens=self.settings.max_tokens,
            )

        # Relaxed model (no strict JSON parser) for recovery from length/parser errors.
        self._llm_relaxed = ChatOpenAI(
            model=self.settings.model,
            temperature=self.settings.temperature,
            api_key=self.settings.api_key,
            max_tokens=self.settings.max_tokens,
            max_completion_tokens=self.settings.max_tokens,
        )

    async def generate_from_prompt(self, prompt: str) -> str:
        if not self._llm:
            raise RuntimeError(self._disabled_reason or "llm_not_initialized")
        try:
            response = await self._llm.ainvoke(prompt)
            return str(response.content).strip()
        except Exception as exc:
            msg = str(exc).lower()
            if ("lengthfinishreasonerror" in msg or "length limit was reached" in msg) and self._llm_relaxed is not None:
                response = await self._llm_relaxed.ainvoke(prompt)
                return str(response.content).strip()
            raise
