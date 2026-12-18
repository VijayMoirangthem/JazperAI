"""Models for Jazper Hands, through our own router (core.llm): one key store, usage tracking and fallbacks.

Freefall has a vendor adapter per provider; we do not need them. This class has the `Provider` shape the copied loop and deciders expect
(`stream(messages, images=...) -> async iterator of text`) and turns it into one `LLMRequest`, with the screenshot as an image content part.
"""
from __future__ import annotations

from typing import AsyncIterator, Sequence

from .commands import model_space
from .providers.base import Frame, Message, ProviderError, StreamTiming, ToolSpec


def image_part(frame: Frame, kind: str = "openai") -> dict:
    """One screenshot as a content part. `kind` is the wire shape of the provider that will read it."""
    if kind == "anthropic":
        return {"type": "image", "source": {"type": "base64", "media_type": frame.mime, "data": frame.b64()}}
    return {"type": "image_url", "image_url": {"url": frame.data_url()}}


def kind_of(pin: str | None) -> str:
    return "anthropic" if (pin or "").startswith("anthropic:") else "openai"


class RouterProvider:
    supports_images = True
    supports_audio_in = False

    def __init__(self, tier: str = "standard", pin: str | None = None, router=None, temperature: float = 0.2, strict: bool = False):
        # strict: the call goes to exactly `pin` and never falls back to another provider (screen pictures may only reach the consented one).
        self.tier, self.pin, self._router, self.temperature, self.strict = tier, pin, router, temperature, strict
        if strict and (not pin or ":" not in pin):
            raise ValueError("a strict provider needs provider:model")
        self.name = f"router:{pin or tier}"
        # The grid the model points on (pixels, or a 0-1000 grid for Qwen3 and Gemini families): the loop converts to the frame's pixels.
        self.coordinate_space = model_space((pin or "").partition(":")[2])
        self.timing = StreamTiming()
        self.usage = None

    async def _get_router(self):
        if self._router is None:
            from core.llm.registry import get_router
            self._router = await get_router()
        return self._router

    def build_request(self, messages: Sequence[Message], images: Sequence[Frame], max_tokens: int):
        from core.llm.types import LLMRequest
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        turns = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        if images:
            kind = kind_of(self.pin)
            parts = [image_part(f, kind) for f in images]
            if not turns or turns[-1]["role"] != "user":
                turns.append({"role": "user", "content": ""})
            turns[-1] = {"role": "user", "content": [{"type": "text", "text": turns[-1]["content"] or "(see the screenshot)"}, *parts]}
        return LLMRequest(messages=turns, system=system, tier=self.tier, max_tokens=max_tokens, temperature=self.temperature, pin=self.pin, cache_system=True)

    async def stream(self, messages: list[Message], *, images: Sequence[Frame] = (), tools: Sequence[ToolSpec] = (), max_tokens: int = 800) -> AsyncIterator[str]:
        from core.llm.types import ProviderError as LLMError
        from core.llm.types import Usage
        self.timing = StreamTiming()
        self.usage = None
        req = self.build_request(messages, images, max_tokens)
        router = await self._get_router()
        try:
            self.timing.mark_headers()
            async for item in (router.stream_pinned(req) if self.strict else router.stream(req)):
                if isinstance(item, Usage):
                    self.usage = item
                    self.timing.input_tokens, self.timing.output_tokens = item.input_tokens, item.output_tokens
                    continue
                if item:
                    self.timing.mark_token()
                    yield item
        except LookupError as e:
            raise ProviderError(f"the chosen model is unavailable: {e}"[:160]) from e
        except LLMError as e:
            raise ProviderError(f"HTTP {_status(str(e))} from the model: {str(e)[:120]}" if _status(str(e)) else str(e)[:160]) from e
        finally:
            self.timing.mark_done()


def _status(text: str) -> int | None:
    import re
    m = re.search(r"\b(4\d\d|5\d\d)\b", text)
    return int(m.group(1)) if m else None
