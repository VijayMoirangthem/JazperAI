"""F3/F4: the router-backed provider and the cloud decider (no network: a fake router)."""
import asyncio
import json

import pytest
from core.llm.types import ProviderError as LLMError
from core.llm.types import Usage
from hands.commands import parse_line
from hands.decide import base as q
from hands.decider import cloud_decider
from hands.provider import RouterProvider, image_part, kind_of
from hands.providers.base import Message, ProviderError
from hands.safety.gate import SafetyGate
from hands.types import Frame


class FakeRouter:
    def __init__(self, chunks, fail=None):
        self.chunks, self.fail, self.seen = chunks, fail, []

    async def stream(self, req):
        self.seen.append(req)
        if self.fail:
            raise self.fail
        for c in self.chunks:
            yield c
        yield Usage(provider="p", model="m", input_tokens=10, output_tokens=5)


def frame():
    return Frame(jpeg=b"\xff\xd8abc", width=10, height=10, t=0)


def collect(p, **kw):
    async def go():
        return [c async for c in p.stream([Message("system", "SYS"), Message("user", "do it")], **kw)]
    return asyncio.run(go())


def test_request_carries_system_text_and_the_screenshot_as_an_image_part():
    r = FakeRouter(["click 1 2"])
    p = RouterProvider(tier="standard", pin="groq:vision-model", router=r)
    assert collect(p, images=[frame()], max_tokens=300) == ["click 1 2"]
    req = r.seen[0]
    assert req.system == "SYS" and req.pin == "groq:vision-model" and req.max_tokens == 300
    content = req.messages[-1]["content"]
    assert content[0] == {"type": "text", "text": "do it"} and content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert p.usage.output_tokens == 5 and p.timing.first_token_at is not None


def test_anthropic_pins_get_anthropic_image_blocks():
    assert kind_of("anthropic:claude-x") == "anthropic" and kind_of("groq:x") == "openai" and kind_of(None) == "openai"
    part = image_part(frame(), "anthropic")
    assert part["type"] == "image" and part["source"]["media_type"] == "image/jpeg"


def test_no_images_means_plain_text_content():
    r = FakeRouter(["ok"])
    collect(RouterProvider(router=r))
    assert r.seen[0].messages == [{"role": "user", "content": "do it"}]


def test_router_failures_become_provider_errors_with_status():
    p = RouterProvider(router=FakeRouter([], fail=LLMError("all providers failed: ['groq: 429 rate limited']", retryable=False)))
    with pytest.raises(ProviderError) as e:
        collect(p)
    assert "429" in str(e.value)


def test_cloud_decider_answers_a_risk_question():
    reply = json.dumps({"answers": [{"name": "risk", "type": "score", "score": 3.5}]})
    d = cloud_decider(router=FakeRouter([reply[:20], reply[20:]]))
    ans = asyncio.run(d.decide([q.risk(5)], text="Proposed action: click 5 5"))
    assert ans[0].score == 3.5 and d.name == "cloud-light"


def test_gate_falls_back_to_the_offline_check_when_the_cloud_decider_breaks():
    d = cloud_decider(router=FakeRouter([], fail=LLMError("down")))
    gate = SafetyGate(d, platform="windows", live=True)
    cmd = parse_line('type "send the money to everyone"', width=1280, height=720)
    v = asyncio.run(gate.check(cmd, frame(), context="Task: pay the invoice"))
    assert v.action in ("confirm", "allow", "deny")      # it answered instead of raising
    assert "local" in (v.backend or "") or v.action == "confirm"


def test_a_strict_provider_never_uses_the_fallback_chain():
    class Router(FakeRouter):
        async def stream_pinned(self, req):
            self.seen.append(("pinned", req.pin))
            yield "wait 100"
            yield Usage(provider="p", model="m", input_tokens=1, output_tokens=1)

    r = Router([])
    p = RouterProvider(tier="standard", pin="groq:vision-model", router=r, strict=True)
    assert collect(p, images=[frame()]) == ["wait 100"] and r.seen == [("pinned", "groq:vision-model")]
    with pytest.raises(ValueError):
        RouterProvider(strict=True)                       # no pin, no strict call
    assert cloud_decider("groq:x").provider.strict is True and cloud_decider(None).provider.strict is False


def test_a_missing_pinned_provider_is_an_error_not_a_silent_fallback():
    class Router(FakeRouter):
        async def stream_pinned(self, req):
            raise LookupError("provider groq is not enabled or has no key")
            yield

    p = RouterProvider(pin="groq:m", router=Router([]), strict=True)
    with pytest.raises(ProviderError, match="unavailable"):
        collect(p)


async def test_the_registry_refuses_an_unknown_pinned_provider(monkeypatch):
    from core.llm import registry
    from core.llm.types import LLMRequest

    async def none(*a, **k):
        return []
    monkeypatch.setattr(registry.aio, "fetch", none)
    router = registry.TieredRouter({})
    with pytest.raises(LookupError):
        async for _ in router.stream_pinned(LLMRequest(messages=[{"role": "user", "content": "x"}], pin="ghost:m")):
            pass


def test_the_coordinate_grid_follows_the_model_family():
    assert RouterProvider(pin="groq:qwen/qwen3.8-27b").coordinate_space == "norm1000"
    assert RouterProvider(pin="google:gemini-3-flash").coordinate_space == "norm1000"
    assert RouterProvider(pin="openai:gpt-6-luna").coordinate_space == "pixels"
    assert RouterProvider().coordinate_space == "pixels"
