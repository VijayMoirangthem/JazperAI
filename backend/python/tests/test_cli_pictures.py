import base64
from core.llm.cli_engine import CliProvider
from core.llm.types import LLMRequest

PNG = base64.b64encode(b"\x89PNG-fake").decode()


def test_cli_splits_text_and_pictures():
    text, pics = CliProvider._split([{"type": "text", "text": "where?"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64," + PNG}}])
    assert text == "where?" and pics == [b"\x89PNG-fake"]
    assert CliProvider._split("plain") == ("plain", [])


def test_cli_prompt_ignores_picture_payload():
    p = CliProvider("x", "echo {model}", "m")
    req = LLMRequest(messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64," + PNG}}]}])
    assert PNG not in p._prompt(req) and "hi" in p._prompt(req)
