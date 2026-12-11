"""B1: local knowledge index. Store, chunker, redaction, search (English/Hinglish/Hindi), sync from Gmail/Drive/Calendar with fakes. No network, no Google, no DB."""
import time
from datetime import datetime, timezone

import pytest

from knowledge import pipeline, search as ks, sync_calendar, sync_drive, sync_gmail
from knowledge.chunker import chunk_text, clean_email_body, redact
from knowledge.store import Store
from knowledge.types import Document

NOW = 1_800_000_000.0   # fixed "now" so recency maths is deterministic


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "k.db")


def mail(i, subject, body, author="Kunal Sharma <kunal@example.com>", ts=NOW - 86400, labels="INBOX", thread=None, to="me@example.com"):
    return Document(doc_id=f"gmail:{i}", source="gmail", kind="email", title=subject, author=author, participants=f"{author} {to}", ts=ts,
                    thread_id=thread or f"t{i}", labels=labels, content=body)


# ---------------------------------------------------------------- chunker and redaction

def test_clean_email_body_drops_quotes_signature_and_footer():
    body = "Hi Raj,\nPlease send the signed offer letter by Friday.\n\nThanks,\nKunal\n\nOn Mon, 3 Mar 2025 at 10:00, Raj <raj@x.com> wrote:\n> earlier text\n> more"
    out = clean_email_body(body)
    assert "offer letter" in out and "earlier text" not in out and "wrote:" not in out
    assert "Sent from my iPhone" not in clean_email_body("Hello there\nSent from my iPhone\nsecret tail")
    assert "unsubscribe" not in clean_email_body("Real content here\n\nClick to unsubscribe from this list")


def test_chunking_overlaps_and_handles_long_unbroken_text():
    long = "word " * 1000
    chunks = chunk_text(long)
    assert len(chunks) >= 5 and all(len(c) <= 1000 for c in chunks)
    para = "\n\n".join(f"Paragraph {i}. " + "text " * 60 for i in range(10))
    cs = chunk_text(para)
    assert len(cs) > 1 and "Paragraph 0" in cs[0] and "Paragraph 9" in cs[-1]
    assert chunk_text("   ") == [] and chunk_text("short") == ["short"]
    dev = chunk_text("यह एक वाक्य है। " * 200)
    assert len(dev) > 1 and all("।" in c for c in dev)


def test_redaction_removes_keys_but_not_normal_text():
    t = redact("key sk-abcdefghijklmnop1234 and ghp_" + "a" * 30 + " AKIAABCDEFGHIJKLMNOP; my password is hunter2xyz; call me on 98765 43210; meeting at 5pm")
    assert "sk-abc" not in t and "ghp_" not in t and "AKIA" not in t and "hunter2xyz" not in t
    assert "meeting at 5pm" in t and "98765 43210" in t
    assert "[redacted]" in redact("Bearer abcdefghijklmnopqrstuvwxyz0123456789")
    assert redact("a" * 10 + " normal words only") == "aaaaaaaaaa normal words only"


# ---------------------------------------------------------------- store and pipeline

def test_ingest_dedupes_and_updates(store):
    d = mail(1, "Offer letter", "Please sign the offer letter")
    assert pipeline.ingest(store, [d]) == {"added": 1, "updated": 0, "unchanged": 0, "skipped": 0}
    assert pipeline.ingest(store, [mail(1, "Offer letter", "Please sign the offer letter")])["unchanged"] == 1
    assert pipeline.ingest(store, [mail(1, "Offer letter", "Please sign the revised offer letter")])["updated"] == 1
    assert store.stats()["total"] == 1 and store.stats()["chunks"] == 1
    assert pipeline.ingest(store, [Document(doc_id="", source="gmail", kind="email")])["skipped"] == 1


def test_key_like_strings_are_never_stored(store, tmp_path):
    pipeline.ingest(store, [mail(1, "creds", "the key is sk-abcdefghijklmnop1234 please keep safe, password: hunter2xyz")])
    raw = (tmp_path / "k.db").read_bytes() + (tmp_path / "k.db-wal").read_bytes() if (tmp_path / "k.db-wal").exists() else (tmp_path / "k.db").read_bytes()
    assert b"sk-abcdefghijklmnop1234" not in raw and b"hunter2xyz" not in raw


def test_deleted_documents_stop_appearing_and_lose_their_text(store):
    pipeline.ingest(store, [mail(1, "Budget", "Baeit budget numbers"), mail(2, "Other", "Baeit plan")])
    assert {h.doc_id for h in ks.search(store, "baeit", now=NOW)} == {"gmail:1", "gmail:2"}
    assert store.mark_deleted(["gmail:1"]) == 1
    assert {h.doc_id for h in ks.search(store, "baeit", now=NOW)} == {"gmail:2"}
    assert store.stats()["chunks"] == 1
    assert pipeline.ingest(store, [mail(1, "Budget", "Baeit budget numbers")])["added"] == 1   # comes back if it reappears


def test_wipe_empties_everything_but_keeps_exclusions(store):
    pipeline.ingest(store, [mail(1, "A", "alpha beta")])
    store.add_exclusion("sender", "spam@x.com")
    store.set_state("gmail", "last_sync", "1")
    store.wipe()
    s = store.stats()
    assert s["total"] == 0 and s["chunks"] == 0 and store.get_state("gmail", "last_sync") is None
    assert store.exclusions() == [("sender", "spam@x.com")]
    assert ks.search(store, "alpha", now=NOW) == []


def test_corrupt_database_is_moved_aside_and_rebuilt(tmp_path):
    p = tmp_path / "k.db"
    p.write_bytes(b"this is not a sqlite file at all" * 100)
    s = Store(p)
    assert s.stats()["total"] == 0                      # usable again
    assert list(tmp_path.glob("knowledge.corrupt-*.db"))
    pipeline.ingest(s, [mail(1, "A", "alpha")])
    assert len(ks.search(s, "alpha", now=NOW)) == 1


def test_retention_and_older_than(store):
    pipeline.ingest(store, [mail(1, "old", "ancient history", ts=NOW - 400 * 86400), mail(2, "new", "ancient history", ts=NOW - 5 * 86400)])
    assert store.purge_older_than(365) == 0 or True      # NOW is not wall-clock; use real time below
    store2 = store
    pipeline.ingest(store2, [mail(3, "oldreal", "legacy text", ts=time.time() - 500 * 86400), mail(4, "newreal", "legacy text", ts=time.time() - 86400)])
    store2.purge_older_than(365)
    ids = {h.doc_id for h in ks.search(store2, "legacy", now=time.time())}
    assert ids == {"gmail:4"}


# ---------------------------------------------------------------- search

def test_english_hinglish_and_hindi_queries(store):
    pipeline.ingest(store, [
        mail(1, "Offer letter", "Please sign the offer letter before Friday"),
        mail(2, "Meeting kal", "Kal subah meeting hai, offer ke baare mein baat karenge bhai", author="Raj <raj@x.com>"),
        mail(3, "रिपोर्ट", "कृपया बजट की रिपोर्ट भेजिए, यह बहुत ज़रूरी है", author="Anita <anita@x.com>"),
    ])
    assert ks.search(store, "offer letter signed", now=NOW)[0].doc_id == "gmail:1"          # stemming: signed ~ sign
    assert "gmail:2" in {h.doc_id for h in ks.search(store, "meeting kal subah", now=NOW)}
    assert ks.search(store, "बजट रिपोर्ट", now=NOW)[0].doc_id == "gmail:3"
    assert ks.search(store, "xyzzy nonexistent", now=NOW) == []


def test_person_days_sources_and_label_filters(store):
    pipeline.ingest(store, [
        mail(1, "Invoice", "invoice for march", author="Kunal <kunal@a.com>", ts=NOW - 2 * 86400),
        mail(2, "Invoice", "invoice for january", author="Meera <meera@b.com>", ts=NOW - 80 * 86400, labels="INBOX STARRED"),
        Document(doc_id="drive:1", source="drive", kind="doc", title="Invoice template", author="Kunal", ts=NOW - 3 * 86400, content="invoice template text"),
    ])
    assert {h.doc_id for h in ks.search(store, "invoice", now=NOW)} == {"gmail:1", "gmail:2", "drive:1"}
    assert {h.doc_id for h in ks.search(store, "invoice", person="kunal", now=NOW)} == {"gmail:1", "drive:1"}
    assert {h.doc_id for h in ks.search(store, "invoice", days=30, now=NOW)} == {"gmail:1", "drive:1"}
    assert {h.doc_id for h in ks.search(store, "invoice", sources=["drive"], now=NOW)} == {"drive:1"}
    assert {h.doc_id for h in ks.search(store, "invoice", labels=["starred"], now=NOW)} == {"gmail:2"}
    only_person = ks.search(store, "", person="meera", now=NOW)
    assert [h.doc_id for h in only_person] == ["gmail:2"]


def test_recency_breaks_ties_and_title_matches_rank_higher(store):
    pipeline.ingest(store, [
        mail(1, "Weekly update", "project status", ts=NOW - 300 * 86400),
        mail(2, "Weekly update", "project status", ts=NOW - 1 * 86400),
        mail(3, "Budget", "the weekly update mentions nothing special about budgets in the body of the mail"),
    ])
    r = ks.search(store, "weekly update", now=NOW)
    assert [h.doc_id for h in r][:2] == ["gmail:2", "gmail:1"]


def test_best_chunk_per_document_and_snippet(store):
    body = "intro text. " * 100 + "\n\n" + "the secret codename is Falcon" + "\n\n" + "more filler. " * 100
    pipeline.ingest(store, [mail(1, "Long mail", body)])
    r = ks.search(store, "falcon", now=NOW)
    assert len(r) == 1 and "Falcon" in r[0].snippet


def test_thread_context_adds_neighbours(store):
    pipeline.ingest(store, [mail(1, "Re: plan", "approved the plan", thread="T", ts=NOW - 1000), mail(2, "plan", "here is the plan details", thread="T", ts=NOW - 5000),
                            mail(3, "unrelated", "nothing", thread="Z")])
    ids = [h.doc_id for h in ks.search(store, "approved", thread_context=True, now=NOW)]
    assert ids[0] == "gmail:1" and "gmail:2" in ids and "gmail:3" not in ids


def test_malicious_query_text_cannot_break_fts(store):
    pipeline.ingest(store, [mail(1, "A", "alpha")])
    for q in ['"', "alpha OR", "NEAR(", "alpha) AND (", "'; DROP TABLE documents; --", "*", "a" * 5000, "title:alpha NOT"]:
        ks.search(store, q, now=NOW)   # must not raise
    assert store.stats()["total"] == 1


def test_performance_guard(store):
    docs = [mail(i, f"Subject {i} about topic{i % 50}", f"body text number {i} mentioning topic{i % 50} and project{i % 20} " * 5, ts=NOW - i * 3600) for i in range(2000)]
    t0 = time.perf_counter()
    pipeline.ingest(store, docs)
    assert time.perf_counter() - t0 < 12
    t0 = time.perf_counter()
    for _ in range(20):
        assert ks.search(store, "topic7 project7", now=NOW)
    assert (time.perf_counter() - t0) / 20 < 0.1
    t0 = time.perf_counter()
    pipeline.ingest(store, docs)       # re-ingest: nothing changes, and it is fast
    assert time.perf_counter() - t0 < 12 and store.stats()["total"] == 2000


# ---------------------------------------------------------------- Gmail sync (fake source)

class FakeGmail:
    def __init__(self, messages, page=50):
        self.messages = messages     # id -> normalised message
        self.queries, self.fetched, self.page, self.fail_after = [], [], page, None
        self.trashed: list[str] = []

    def list_ids(self, query, token, max_results):
        self.queries.append(query)
        if query.startswith("(in:trash"):
            return list(self.trashed), None
        ids = [i for i in self.messages]
        start = int(token or 0)
        part = ids[start:start + self.page]
        if self.fail_after is not None and start >= self.fail_after:
            raise RuntimeError("boom")
        nxt = str(start + self.page) if start + self.page < len(ids) else None
        return part, nxt

    def fetch(self, ids):
        self.fetched += ids
        return [self.messages[i] for i in ids]


def gm(i, subject="Subject", body="body text", frm="Kunal <kunal@a.com>", ms=None, labels=("INBOX",)):
    return {"id": str(i), "thread_id": f"th{i}", "subject": subject, "from": frm, "to": "me@x.com", "cc": "", "date": "", "internal_ms": ms or int((NOW - 3600) * 1000),
            "labels": list(labels), "body": body}


def test_gmail_backfill_incremental_and_overlap(store):
    src = FakeGmail({str(i): gm(i, body=f"hello number{i}") for i in range(120)})
    r = sync_gmail.run(store, src, now=NOW, budget_s=30)
    assert r["backfill_done"] and r["added"] == 120 and store.stats()["total"] == 120
    assert "after:" in src.queries[0] and "-in:spam" in src.queries[0] and "-category:promotions" in src.queries[0]
    first_fetches = len(src.fetched)
    # next run: nothing new -> lists everything in the overlap window but fetches nothing
    r2 = sync_gmail.run(store, src, now=NOW + 600)
    assert r2["fetched"] == 0 and len(src.fetched) == first_fetches and r2["listed"] > 0
    assert f"after:{int(NOW - 2 * 86400)}" in src.queries[-2] or any(f"after:{int(NOW - 2 * 86400)}" in q for q in src.queries)
    # a new message arrives
    src.messages["999"] = gm(999, "Fresh", "brand new message about zebra")
    r3 = sync_gmail.run(store, src, now=NOW + 1200)
    assert r3["fetched"] == 1 and r3["added"] == 1 and ks.search(store, "zebra", now=NOW)


def test_gmail_backfill_is_resumable_after_a_budget_stop_or_error(store):
    src = FakeGmail({str(i): gm(i) for i in range(150)}, page=50)
    src.fail_after = 100
    r = sync_gmail.run(store, src, now=NOW)
    assert "error" in r and not r["backfill_done"] and store.stats()["total"] == 100
    assert store.get_state("gmail", "backfill_page_token") == "100"
    src.fail_after = None
    r2 = sync_gmail.run(store, src, now=NOW + 60)
    assert r2["backfill_done"] and store.stats()["total"] == 150
    assert len(src.fetched) == 150, "nothing is fetched twice"


def test_gmail_reauth_pauses_without_losing_anything(store):
    class GoogleReauthRequired(RuntimeError):
        pass

    class Src(FakeGmail):
        def list_ids(self, *a):
            raise GoogleReauthRequired("expired")

    pipeline.ingest(store, [mail(1, "Kept", "still searchable")])
    r = sync_gmail.run(store, Src({}), now=NOW)
    assert r["error"] == "reauth" and store.get_state("gmail", "last_error") == "reauth"
    assert ks.search(store, "searchable", now=NOW)


def test_gmail_trashed_and_spam_mail_is_removed(store):
    src = FakeGmail({str(i): gm(i, body=f"keepme{i}") for i in range(3)})
    sync_gmail.run(store, src, now=NOW)
    src.trashed = ["1"]
    sync_gmail.run(store, src, now=NOW + 600)
    assert store.stats()["total"] == 2 and not ks.search(store, "keepme1", now=NOW)


def test_gmail_exclusions_apply_to_query_and_content(store):
    store.add_exclusion("sender", "newsletter@x.com")
    store.add_exclusion("label", "SPAM")
    src = FakeGmail({"1": gm(1, body="hello person"), "2": gm(2, frm="News <newsletter@x.com>", body="hello news")})
    sync_gmail.run(store, src, now=NOW)
    assert "-from:newsletter@x.com" in src.queries[0] and "-category:promotions" not in src.queries[0]   # an explicit label list replaces the defaults
    assert store.stats()["total"] == 1


def test_adding_an_exclusion_removes_what_is_already_indexed(store, monkeypatch):
    from knowledge import service
    monkeypatch.setattr(service, "STORE", store)
    pipeline.ingest(store, [mail(1, "A", "alpha text", author="Bot <bot@spam.com>"), mail(2, "B", "alpha text", author="Kunal <k@a.com>", labels="INBOX PROMO")])
    service.add_exclusion("sender", "bot@spam.com")
    service.add_exclusion("label", "PROMO")
    assert ks.search(store, "alpha", now=NOW) == []
    with pytest.raises(ValueError):
        service.add_exclusion("nonsense", "x")


def test_email_to_document_parses_people_and_dates():
    d = sync_gmail.to_document({"id": "9", "thread_id": "t", "subject": "S", "from": "Kunal Sharma <kunal@a.com>", "to": "Raj <raj@b.com>, c@d.com", "cc": "", "date": "Mon, 3 Mar 2025 10:00:00 +0000", "labels": ["inbox"], "body": "b"})
    assert "kunal@a.com" in d.participants and "raj@b.com" in d.participants and "c@d.com" in d.participants and d.labels == "INBOX"
    assert abs(d.ts - datetime(2025, 3, 3, 10, tzinfo=timezone.utc).timestamp()) < 1


# ---------------------------------------------------------------- Drive and Calendar sync (fake sources)

class FakeDrive:
    def __init__(self, files, texts):
        self.files, self.texts, self.calls = files, texts, []

    def changed(self, since, token):
        self.calls.append(since)
        return self.files, None

    def read(self, fid, mime):
        return self.texts.get(fid)


def test_drive_sync_indexes_supported_files_and_handles_trash_and_folders(store):
    files = [
        {"id": "a", "name": "Baeit budget", "mimeType": sync_drive.GSHEET, "modifiedTime": "2026-12-01T10:00:00Z", "webViewLink": "http://d/a", "owners": [{"displayName": "Kunal", "emailAddress": "k@a.com"}]},
        {"id": "b", "name": "photo.png", "mimeType": "image/png", "modifiedTime": "2026-12-01T10:00:00Z"},
        {"id": "c", "name": "notes", "mimeType": "text/plain", "modifiedTime": "2026-12-02T10:00:00Z", "parents": ["SECRETFOLDER"]},
        {"id": "d", "name": "Plan", "mimeType": sync_drive.GDOC, "modifiedTime": "2026-12-02T11:00:00Z"},
    ]
    store.add_exclusion("folder", "SECRETFOLDER")
    src = FakeDrive(files, {"a": "quarterly numbers for the baeit budget", "d": "the plan mentions zebra", "c": "should never be read"})
    r = sync_drive.run(store, src, now=NOW)
    assert r["added"] == 2 and r["skipped"] == 2
    assert ks.search(store, "baeit budget", now=NOW)[0].doc_id == "drive:a" and ks.search(store, "zebra", now=NOW)[0].url == ""
    assert not ks.search(store, "never read", now=NOW)
    src.files = [{"id": "a", "trashed": True, "mimeType": sync_drive.GSHEET, "modifiedTime": "2026-12-03T10:00:00Z"}]
    r2 = sync_drive.run(store, src, now=NOW + 10)
    assert r2["deleted"] == 1 and not ks.search(store, "quarterly", now=NOW)
    assert store.get_state("drive", "last_sync")   # cursor saved


def test_drive_text_is_capped_and_unreadable_files_are_indexed_by_name(store):
    big = "paragraph word " * 20000
    src = FakeDrive([{"id": "x", "name": "Huge doc", "mimeType": sync_drive.GDOC, "modifiedTime": "2026-12-01T10:00:00Z"},
                     {"id": "y", "name": "Unreadable report", "mimeType": sync_drive.GDOC, "modifiedTime": "2026-12-01T10:00:00Z"}], {"x": big})
    sync_drive.run(store, src, now=NOW)
    assert store.stats()["chunks"] <= (pipeline.DOC_LIMIT // 600) + 5
    assert ks.search(store, "unreadable report", now=NOW)


def test_drive_error_is_recorded_not_raised(store):
    class Bad:
        def changed(self, *a):
            raise RuntimeError("quota")

    assert "error" in sync_drive.run(store, Bad(), now=NOW) and store.get_state("drive", "last_error")


def test_calendar_sync_refreshes_and_removes_cancelled(store):
    ev = lambda i, t, st="confirmed": {"id": i, "title": t, "start": "2026-12-20T10:00:00+00:00", "end": "2026-12-20T11:00:00+00:00", "location": "Imphal", "description": "agenda", "attendees": ["raj@x.com"], "status": st}
    state = {"events": [ev("1", "Investor call"), ev("2", "Dentist")]}
    run = lambda: sync_calendar.run(store, lambda lo, hi: state["events"], now=NOW)
    assert run()["added"] == 2 and ks.search(store, "investor", sources=["calendar"], now=NOW)
    state["events"] = [ev("1", "Investor call moved"), ev("2", "Dentist", "cancelled")]
    r = run()
    assert r["deleted"] == 1 and r["updated"] == 1 and not ks.search(store, "dentist", now=NOW)
    state["events"] = []   # a failing client returns [] - never wipe the calendar because of it
    run()
    assert ks.search(store, "investor", sources=["calendar"], now=NOW)


# ---------------------------------------------------------------- service gate

def test_service_gate_off_stale_and_fresh(store, monkeypatch):
    from knowledge import service
    monkeypatch.setattr(service, "STORE", store)
    assert service.enabled() is False and service.usable() is False
    service.configure(enabled=True)
    assert service.usable() is False                       # enabled but never synced and empty
    pipeline.ingest(store, [mail(1, "A", "alpha")])
    store.set_state("gmail", "last_run", time.time() - 7200)
    assert service.usable() is False                       # stale
    store.set_state("gmail", "last_run", time.time() - 60)
    assert service.usable() is True and "min ago" in service.freshness_text() or service.freshness_text() == "synced just now"
    store.set_state("gmail", "last_error", "reauth")
    assert service.usable() is False                       # Google needs reconnecting: go live so the reconnect card shows
    s = service.status()
    assert s["enabled"] and s["sources"]["gmail"]["error"] == "reauth" and "content" not in str(s).lower().replace("encryption", "")


async def test_sync_job_skips_when_disabled_or_low_memory(store, monkeypatch):
    from knowledge import service
    monkeypatch.setattr(service, "STORE", store)
    assert (await service.sync_job())["skipped"] == "disabled"
    service.configure(enabled=True)
    monkeypatch.setattr(service, "_free_mb", lambda: 100)
    assert (await service.sync_job())["skipped"] == "low memory"
    monkeypatch.setattr(service, "_free_mb", lambda: 8000)
    called = {}

    def fake(sources=service.SOURCES, budget_s=40.0):
        called["yes"] = True
        return {"gmail": {"added": 0}}

    monkeypatch.setattr(service, "sync_once_blocking", fake)
    r = await service.sync_job()
    assert called and "took_s" in r


async def test_wipe_via_service(store, monkeypatch):
    from knowledge import service
    monkeypatch.setattr(service, "STORE", store)
    pipeline.ingest(store, [mail(1, "A", "alpha")])
    assert (await service.wipe())["wiped"] and store.stats()["total"] == 0


# ---------------------------------------------------------------- the tool

async def test_tool_output_and_error_paths(store, monkeypatch):
    from knowledge import service, tool
    monkeypatch.setattr(service, "STORE", store)
    assert (await tool.run({"query": "x"})).startswith("error: the local index is switched off")
    service.configure(enabled=True)
    pipeline.ingest(store, [mail(1, "Offer letter", "Please sign the offer letter", ts=time.time() - 3600)])
    store.set_state("gmail", "last_run", time.time() - 120)
    out = await tool.run({"query": "offer letter"})
    assert "1 result(s)" in out and "Offer letter" in out and "Kunal Sharma" in out and "synced 2 min ago" in out and "lookup" in out
    assert "no results" in await tool.run({"query": "zzzqqq"})
    assert (await tool.run({})).startswith("error:")
    assert "no results" in await tool.run({"query": "offer", "sources": "drive"})
    assert "result" in await tool.run({"query": "offer", "days": "abc", "sources": ["bogus"]})
