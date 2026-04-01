from __future__ import annotations


def build_unified_context(swagger: str | None, textual_requirements: str | None) -> str:
    parts: list[str] = []
    if swagger:
        parts.append("Swagger/OpenAPI:\n" + swagger.strip())
    if textual_requirements:
        parts.append("Text requirements:\n" + textual_requirements.strip())
    return "\n\n".join(parts).strip()
