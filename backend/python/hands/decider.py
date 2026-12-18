"""The cloud decision model for the safety gate: typed yes/no/score questions answered as strict JSON by a light model through our router.

The gate treats every failure as "use the offline check, and ask if that is unsure": this module only has to answer or raise.
"""
from __future__ import annotations

from .decide.structured import StructuredDecider
from .provider import RouterProvider


def cloud_decider(pin: str | None = None, router=None) -> StructuredDecider:
    """With a pin the questions (which carry screenshots) go to exactly that provider and nowhere else; without one, to the router's light tier."""
    d = StructuredDecider(RouterProvider(tier="light", pin=pin, router=router, temperature=0.0, strict=bool(pin)))
    d.name = "cloud-light"
    return d
