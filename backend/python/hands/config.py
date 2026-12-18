"""Hands settings that the copied modules read. Jazper keeps its keys in the vault and environment; these are the names to scrub from any text."""
from __future__ import annotations

DEFAULT_KEY_ENVS: dict[str, list[str]] = {
    "jazper": ["AI_API_KEY", "GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "TTS_FALLBACK_API_KEY", "EMBEDDING_API_KEY"],
}
