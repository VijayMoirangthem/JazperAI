"""Adapters from our existing Google clients (same tokens, same scopes, read-only calls) to the sync interfaces. Blocking: run in a worker thread."""
from __future__ import annotations


class RealGmail:
    def __init__(self):
        from core.services import gmail_service as g
        self.g = g
        self.svc, _ = g._get_service()

    def list_ids(self, query: str, page_token: str | None, max_results: int) -> tuple[list[str], str | None]:
        kw = {"userId": "me", "q": query, "maxResults": max_results}
        if page_token:
            kw["pageToken"] = page_token
        if query.startswith("(in:trash"):   # only the explicit "find trashed mail" query (the normal query EXCLUDES trash and spam)
            kw["includeSpamTrash"] = True
        res = self.svc.users().messages().list(**kw).execute()
        return [m["id"] for m in res.get("messages", [])], res.get("nextPageToken")

    def _norm(self, m: dict) -> dict:
        g = self.g
        h = m.get("payload", {}).get("headers", [])
        return {"id": m["id"], "thread_id": m.get("threadId"), "subject": g._header(h, "Subject"), "from": g._header(h, "From"), "to": g._header(h, "To"),
                "cc": g._header(h, "Cc"), "date": g._header(h, "Date"), "internal_ms": int(m.get("internalDate") or 0), "labels": m.get("labelIds", []),
                "body": g._decode_body(m.get("payload", {})) or m.get("snippet", "")}

    def fetch(self, ids: list[str]) -> list[dict]:
        out: dict[str, dict] = {}

        def cb(request_id, response, exception):
            if exception is None and response:
                out[request_id] = self._norm(response)

        for i in range(0, len(ids), 50):
            try:
                b = self.svc.new_batch_http_request(callback=cb)
                for mid in ids[i:i + 50]:
                    b.add(self.svc.users().messages().get(userId="me", id=mid, format="full"), request_id=mid)
                b.execute()
            except Exception:  # noqa: BLE001 - the one-by-one path below fills in whatever the batch missed
                pass
        for mid in ids:
            if mid not in out:
                try:
                    out[mid] = self._norm(self.svc.users().messages().get(userId="me", id=mid, format="full").execute())
                except Exception:  # noqa: BLE001 - one unreadable message must not stop the sync
                    continue
        return [out[i] for i in ids if i in out]


class RealDrive:
    FIELDS = "nextPageToken, files(id,name,mimeType,modifiedTime,webViewLink,parents,owners(displayName,emailAddress),trashed)"

    def __init__(self):
        from core.services import drive_service as d
        self.d = d

    def changed(self, since_iso: str, page_token: str | None) -> tuple[list[dict], str | None]:
        d = self.d
        res = d._call(lambda: d._drive().files().list(q=f"modifiedTime > '{since_iso}'", orderBy="modifiedTime", pageSize=100, pageToken=page_token or None,
                                                      fields=self.FIELDS, supportsAllDrives=True, includeItemsFromAllDrives=True).execute())
        return res.get("files", []), res.get("nextPageToken")

    def read(self, file_id: str, mime: str) -> str | None:
        try:
            return self.d.read_file(file_id, 40_000).get("content")
        except Exception:  # noqa: BLE001 - unreadable file: index its name only
            return None


def real_calendar_events(time_min: str, time_max: str) -> list[dict]:
    from core.services import calendar_service as c
    return c.get_events(time_min, time_max, max_results=250)
