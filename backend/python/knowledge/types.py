from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Document:
    """One indexable item, whatever its source. `doc_id` is stable (`gmail:<msgid>`, `drive:<fileid>`, `cal:<eventid>`) so re-ingesting is idempotent."""
    doc_id: str
    source: str                     # gmail | drive | calendar
    kind: str                       # email | doc | sheet | text | pdf | event
    title: str = ""
    author: str = ""
    participants: str = ""          # space separated names/addresses (searched when a person filter is used)
    ts: float = 0.0                 # unix seconds: sent / modified / start
    thread_id: str = ""
    url: str = ""
    labels: str = ""                # space separated, upper-case
    content: str = ""
    metadata: dict = field(default_factory=dict)
    deleted: bool = False


@dataclass
class Hit:
    doc_id: str
    source: str
    kind: str
    title: str
    author: str
    ts: float
    url: str
    thread_id: str
    snippet: str
    score: float
    labels: str = ""
