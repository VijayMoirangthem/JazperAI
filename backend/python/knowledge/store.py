"""SQLite (WAL) + FTS5 store for the knowledge index. One file under storage/knowledge/, local only."""
from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import threading
import time
from pathlib import Path

log = logging.getLogger("jasper.knowledge")
ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATH = ROOT / "storage" / "knowledge" / "knowledge.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY, source TEXT NOT NULL, kind TEXT, title TEXT, author TEXT, participants TEXT, ts REAL, thread_id TEXT, url TEXT,
  labels TEXT, content_hash TEXT, indexed_at REAL, deleted INTEGER DEFAULT 0, metadata TEXT
);
CREATE INDEX IF NOT EXISTS doc_source_ts ON documents(source, ts);
CREATE INDEX IF NOT EXISTS doc_thread ON documents(thread_id);
CREATE TABLE IF NOT EXISTS chunks (id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT NOT NULL, idx INTEGER, text TEXT, hash TEXT);
CREATE INDEX IF NOT EXISTS chunk_doc ON chunks(doc_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, title, author, tokenize='porter unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS embeddings (chunk_id INTEGER PRIMARY KEY, space TEXT, vec BLOB);
CREATE TABLE IF NOT EXISTS sync_state (source TEXT, key TEXT, value TEXT, PRIMARY KEY (source, key));
CREATE TABLE IF NOT EXISTS exclusions (kind TEXT, value TEXT, PRIMARY KEY (kind, value));
"""


class Store:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else DEFAULT_PATH
        self._lock = threading.RLock()
        self._ready = False

    # ---- connection ----
    def _open(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(str(self.path), timeout=10)
        try:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.Error:
            c.close()   # a corrupt file must not stay locked (Windows cannot move it aside while a handle is open)
            raise
        return c

    @contextlib.contextmanager
    def conn(self):
        with self._lock:
            if not self._ready:
                self._init()
            c = self._open()
            try:
                with c:
                    yield c
            finally:
                c.close()

    def _init(self) -> None:
        """Create the schema; a corrupt file is moved aside and rebuilt (the next backfill refills it)."""
        try:
            c = self._open()
            try:
                if self.path.exists() and c.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise sqlite3.DatabaseError("quick_check failed")
                c.executescript(SCHEMA)
                c.commit()
            finally:
                c.close()
        except sqlite3.DatabaseError as e:
            aside = self.path.with_name(f"knowledge.corrupt-{int(time.time())}.db")
            log.error("knowledge index is corrupt (%s); moved to %s and rebuilding", e, aside.name)
            for suffix in ("", "-wal", "-shm"):
                p = Path(str(self.path) + suffix)
                if p.exists():
                    try:
                        p.replace(aside if suffix == "" else Path(str(aside) + suffix))
                    except OSError:
                        p.unlink(missing_ok=True)
            c = self._open()
            try:
                c.executescript(SCHEMA)
                c.commit()
            finally:
                c.close()
        self._ready = True

    # ---- documents ----
    def content_hash(self, doc_id: str) -> str | None:
        with self.conn() as c:
            r = c.execute("SELECT content_hash, deleted FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        return None if r is None else (r["content_hash"] if not r["deleted"] else "__deleted__")

    def known_ids(self, source: str, ids: list[str]) -> set[str]:
        out: set[str] = set()
        with self.conn() as c:
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                q = f"SELECT doc_id FROM documents WHERE source=? AND deleted=0 AND doc_id IN ({','.join('?' * len(part))})"
                out |= {r["doc_id"] for r in c.execute(q, [source, *part])}
        return out

    def upsert(self, doc, chunks: list[str], chash: str) -> str:
        return self.upsert_many([(doc, chunks, chash)])[0]

    def upsert_many(self, items: list[tuple]) -> list[str]:
        """Each item (doc, chunks, content_hash) -> 'added' | 'updated' | 'unchanged'. One transaction for the whole batch (one fsync, not one per document)."""
        results = []
        with self.conn() as c:
            for doc, chunks, chash in items:
                results.append(self._upsert_one(c, doc, chunks, chash))
        return results

    def _upsert_one(self, c, doc, chunks: list[str], chash: str) -> str:
        old = c.execute("SELECT content_hash, deleted FROM documents WHERE doc_id=?", (doc.doc_id,)).fetchone()
        if old is not None and old["content_hash"] == chash and not old["deleted"]:
            c.execute("UPDATE documents SET labels=?, ts=?, indexed_at=? WHERE doc_id=?", (doc.labels, doc.ts, time.time(), doc.doc_id))
            return "unchanged"
        if old is not None:
            self._drop_chunks(c, doc.doc_id)
        c.execute(
            "INSERT INTO documents (doc_id, source, kind, title, author, participants, ts, thread_id, url, labels, content_hash, indexed_at, deleted, metadata) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0,?) ON CONFLICT(doc_id) DO UPDATE SET source=excluded.source, kind=excluded.kind, title=excluded.title, "
            "author=excluded.author, participants=excluded.participants, ts=excluded.ts, thread_id=excluded.thread_id, url=excluded.url, labels=excluded.labels, "
            "content_hash=excluded.content_hash, indexed_at=excluded.indexed_at, deleted=0, metadata=excluded.metadata",
            (doc.doc_id, doc.source, doc.kind, doc.title, doc.author, doc.participants, doc.ts, doc.thread_id, doc.url, doc.labels, chash, time.time(),
             json.dumps(doc.metadata or {}, ensure_ascii=False)))
        for i, text in enumerate(chunks):
            cur = c.execute("INSERT INTO chunks (doc_id, idx, text, hash) VALUES (?,?,?,?)", (doc.doc_id, i, text, str(hash(text))))
            c.execute("INSERT INTO chunks_fts (rowid, text, title, author) VALUES (?,?,?,?)", (cur.lastrowid, text, doc.title, doc.author))
        return "added" if old is None or old["deleted"] else "updated"

    @staticmethod
    def _drop_chunks(c, doc_id: str) -> None:
        ids = [r["id"] for r in c.execute("SELECT id FROM chunks WHERE doc_id=?", (doc_id,))]
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            marks = ",".join("?" * len(part))
            c.execute(f"DELETE FROM chunks_fts WHERE rowid IN ({marks})", part)
            c.execute(f"DELETE FROM embeddings WHERE chunk_id IN ({marks})", part)
        c.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))

    def mark_deleted(self, doc_ids: list[str]) -> int:
        """Trashed/removed at the source: stop returning it and drop its text (the row stays so re-adding is cheap to detect)."""
        n = 0
        with self.conn() as c:
            for d in doc_ids:
                r = c.execute("SELECT deleted FROM documents WHERE doc_id=?", (d,)).fetchone()
                if r is not None and not r["deleted"]:
                    self._drop_chunks(c, d)
                    c.execute("UPDATE documents SET deleted=1, content_hash='', indexed_at=? WHERE doc_id=?", (time.time(), d))
                    n += 1
        return n

    def purge_older_than(self, days: int) -> int:
        cutoff = time.time() - days * 86400
        with self.conn() as c:
            ids = [r["doc_id"] for r in c.execute("SELECT doc_id FROM documents WHERE ts>0 AND ts<? AND source!='calendar'", (cutoff,))]
            for d in ids:
                self._drop_chunks(c, d)
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                c.execute(f"DELETE FROM documents WHERE doc_id IN ({','.join('?' * len(part))})", part)
        return len(ids)

    def purge_source_before(self, source: str, ts: float) -> int:
        """Drop documents of one source older than ts (calendar window moves; events outside it are removed)."""
        with self.conn() as c:
            ids = [r["doc_id"] for r in c.execute("SELECT doc_id FROM documents WHERE source=? AND ts<?", (source, ts))]
            for d in ids:
                self._drop_chunks(c, d)
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                c.execute(f"DELETE FROM documents WHERE doc_id IN ({','.join('?' * len(part))})", part)
        return len(ids)

    def purge_excluded(self, source: str, where_sql: str, args: list) -> int:
        with self.conn() as c:
            ids = [r["doc_id"] for r in c.execute(f"SELECT doc_id FROM documents WHERE source=? AND deleted=0 AND ({where_sql})", [source, *args])]
        return self.mark_deleted(ids)

    # ---- state / settings ----
    def get_state(self, source: str, key: str, default: str | None = None) -> str | None:
        with self.conn() as c:
            r = c.execute("SELECT value FROM sync_state WHERE source=? AND key=?", (source, key)).fetchone()
        return default if r is None else r["value"]

    def set_state(self, source: str, key: str, value) -> None:
        with self.conn() as c:
            if value is None:
                c.execute("DELETE FROM sync_state WHERE source=? AND key=?", (source, key))
            else:
                c.execute("INSERT INTO sync_state (source, key, value) VALUES (?,?,?) ON CONFLICT(source, key) DO UPDATE SET value=excluded.value", (source, key, str(value)))

    def exclusions(self, kind: str | None = None) -> list[tuple[str, str]]:
        with self.conn() as c:
            q, a = ("SELECT kind, value FROM exclusions WHERE kind=?", (kind,)) if kind else ("SELECT kind, value FROM exclusions", ())
            return [(r["kind"], r["value"]) for r in c.execute(q, a)]

    def add_exclusion(self, kind: str, value: str) -> None:
        with self.conn() as c:
            c.execute("INSERT OR IGNORE INTO exclusions (kind, value) VALUES (?,?)", (kind, value.strip()))

    def remove_exclusion(self, kind: str, value: str) -> None:
        with self.conn() as c:
            c.execute("DELETE FROM exclusions WHERE kind=? AND value=?", (kind, value.strip()))

    # ---- housekeeping ----
    def stats(self) -> dict:
        with self.conn() as c:
            by = {r["source"]: r["n"] for r in c.execute("SELECT source, count(*) n FROM documents WHERE deleted=0 GROUP BY source")}
            chunks = c.execute("SELECT count(*) n FROM chunks").fetchone()["n"]
            emb = c.execute("SELECT count(*) n FROM embeddings").fetchone()["n"]
            span = c.execute("SELECT min(ts) lo, max(ts) hi FROM documents WHERE deleted=0 AND ts>0 AND source='gmail'").fetchone()
        size = 0
        for suffix in ("", "-wal"):
            try:
                size += Path(str(self.path) + suffix).stat().st_size
            except OSError:
                pass
        return {"documents": by, "total": sum(by.values()), "chunks": chunks, "embeddings": emb, "bytes": size,
                "oldest_mail": span["lo"], "newest_mail": span["hi"]}

    def wipe(self) -> None:
        """Delete everything: documents, text, vectors, sync state (exclusions are kept: they are settings, not data)."""
        with self.conn() as c:
            for t in ("chunks_fts", "embeddings", "chunks", "documents", "sync_state"):
                c.execute(f"DELETE FROM {t}")
        try:
            c = self._open()
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            c.execute("VACUUM")
            c.close()
        except sqlite3.Error:
            pass

    def vacuum(self) -> None:
        try:
            c = self._open()
            c.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('optimize')")
            c.commit()
            c.execute("VACUUM")
            c.close()
        except sqlite3.Error as e:
            log.warning("knowledge vacuum failed: %s", e)
