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
