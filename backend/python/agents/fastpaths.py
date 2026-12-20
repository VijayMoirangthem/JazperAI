"""Deterministic fast paths for requests Jasper must never get wrong or slow, whatever model happens to be serving it.

Free/fallback models are sometimes weak (or 10 s per call). For the handful of things the founder asks all the time (Drive files, clear chat,
usage/provider, health, "make you smarter") we do not need an LLM at all: match the intent, run the real tool, and answer in one or two
lines. Everything else still goes to the normal tool loop. Events have the same shape as jasper_tools.stream_with_tools.
"""
import asyncio
import json
import re
from collections.abc import AsyncIterator

from agents import connector

Event = dict

DRIVE = re.compile(r"\b(g\s?drive|google\s?drive|drive)\b", re.I)
DRIVE_LIST = re.compile(r"\b(latest|recent|newest|last|names?|list|show|get|files?|modified)\b", re.I)
APPROVED = re.compile(r"i approved google \((drive|docs|sheets|gmail|calendar|cloud)\)", re.I)
CLEAR = re.compile(r"\b(delete|clear|wipe|remove|erase)\b.*\b(chats?|history|messages?|conversation)\b|\b(chats?|history)\b.*\b(delete|clear|wipe|remove)\b", re.I)
USAGE = re.compile(r"\b(tokens?|usage|quota|credits?|provider|which model|what model|how much)\b.*\b(left|remaining|used|using|use|usage|provider|model|spent|cost)\b|\bwhich provider\b", re.I)
HEALTH = re.compile(r"\b(system|backend|everything)\b.*\b(health|status|ok|working|running)\b|\bhealth check\b", re.I)
EMAIL = re.compile(r"\b(e-?mails?|inbox|gmail|mail|messages? from)\b|ईमेल|ई-मेल|मेल", re.I)  # an email request must never be turned into a Drive file search
SMARTER = re.compile(r"\b(smarter|more powerful|more capable|upgrade you|improve you|what should i connect)\b", re.I)


OPEN = re.compile(r"\b(open(?:ing)?|show(?:ing)?|view(?:ing)?|play(?:ing)?|let me see|display(?:ing)?|pull(?:ing)? up|bring(?:ing)? up|look at|want to see|see)\b", re.I)
READ = re.compile(r"\b(overview|summar(y|ise|ize)|what'?s (in|inside)|contents?|read|tell me what)\b", re.I)
_NAME_BEFORE_KIND = re.compile(r"\b(?:open(?:ing)?|show(?:ing)?|view(?:ing)?|play(?:ing)?|read(?:ing)?|see|display(?:ing)?|bring(?:ing)? up|look at|want to see|pull(?:ing)? up|summari[sz]e)\s+(?:me\s+)?(?:the\s+|my\s+|that\s+)?[\"'“]?([A-Za-z0-9][^\"'”.?!]{2,70}?)[\"'”]?\s+(?:doc|document|file|sheet|spreadsheet|pdf|song|video|audio|presentation|slides)\b", re.I)
_NAME_AFTER_KIND = re.compile(r"(?:(?:with\s+)?the\s+name|called|named|name|file|doc(?:ument)?|sheet|song|audio|pdf|video)\s+(?:(?:called|named|of)\s+)?[\"'“]?(?!(?:with|the|called|named|of|again|please|something)\b)([A-Za-z0-9][^\"'”.?!]{2,70})", re.I)


class _FileName:
    """File reference in a sentence: 'open the Sir Jasper AI doc' (name before the kind) or 'the doc called Sir Jasper AI' (name after). `.search(text)` returns a match whose group(1) is the name."""

    @staticmethod
    def search(text: str):
        return _NAME_BEFORE_KIND.search(text) or _NAME_AFTER_KIND.search(text)


FILE_NAME = _FileName()


PC_APP = r"(chrome|google chrome|edge|firefox|browser|notepad|calculator|paint|word|excel|powerpoint|vs ?code|spotify|file explorer|explorer|terminal|settings|whatsapp|youtube)"
PC_TASK = re.compile(rf"^\s*(?:please\s+|can you\s+|could you\s+|jasper[, ]+|hey\s+)*(?:open|launch|start|visit|browse|go to)\s+(?!the\s+\S+\s+(?:doc|file|sheet|pdf)\b)\S.{{0,100}}$|\b(chrome|browser|notepad|bookmyshow|book my show|youtube|netflix|amazon)\b.*\b(open|search|go|type|play|book|watch|click)\b|^\s*(?:please\s+|can you\s+|could you\s+|jasper[, ]+)*(?:open|launch|start|run|go to|search|type|write|click|play)\b.*\b{PC_APP}\b|\b(on|in|using) (my|the) (pc|computer|laptop|desktop)\b|\b(control|use) my (pc|computer|laptop)\b|\b(my|the) (pc|computer|laptop) (screen|and)\b", re.I)
PC_STATUS = re.compile(r"^\s*(status|what happened|what'?s happening|did it (work|finish|open|run)|is it (done|working|running)|done\??|any (progress|update)|progress)\b", re.I)
PC_STOP = re.compile(r"^\s*(stop|cancel|abort)\b.*\b(pc|computer|control|task|it)\b", re.I)


def _hands_line(run: dict | None, last: dict | None) -> str:
    """One truthful sentence about the Hands task, from the real service state (never from a model)."""
    r = run or last
    if not r:
        return "No PC task has run yet."
    state, status, summary = r.get("state"), r.get("status"), (r.get("summary") or "").strip()
    task = (r.get("task") or "")[:80]
    if state in ("starting", "running"):
        n = r.get("actions") or 0
        return f"Working on '{task}': {r.get('turns') or 0} look(s) at the screen, {n} action(s) so far."
    if status == "done":
        return f"Finished '{task}'. {summary}".strip()
    if status == "unverified":
        return f"I tried '{task}' but could not confirm on the screen that it worked, so please check your PC. {summary}".strip()
    if status == "not_approved":
        return f"Not started: it was not approved in time. {summary}".strip()
    return f"It did not finish '{task}' ({status or state}). {summary or (r.get('error') or '')}".strip()


async def _pc(text: str) -> AsyncIterator[Event]:
    """Control the founder's PC. The real Hands service decides (settings, consent, approval); the chat model is not involved.
    The approval card and every step are shown right here in the chat, and the ending is the service's real result."""
    import time
    from hands import service as hands
    yield _tool("computer", "Asking to use your PC", "running")
    before = dict(hands.status().get("last") or {})
    try:
        await hands.start(text, source="chat", requester="jasper")
    except hands.HandsRefused as e:
        yield _tool("computer", "Asking to use your PC", "error", str(e)[:200])
        yield {"delta": f"I can't do that yet: {e}"}
        return
    except Exception as e:  # noqa: BLE001
        yield _tool("computer", "Asking to use your PC", "error", str(e)[:120])
        yield {"delta": "Controlling the PC failed to start. Check the Control my PC page."}
        return
    yield _tool("computer", "Asking to use your PC", "ok", "waiting for your approval")
    rid, summary = None, ""
    auto = bool(hands.settings().get("auto_approve"))
    if auto:
        yield {"delta": "Starting on your PC now (auto-approved). Esc twice on the PC, or Stop, ends it at any time."}
    for _ in range(0 if auto else 10):  # the approval row is written a moment after start returns
        try:
            from memory.db import aio
            rows = await aio.fetch("SELECT request_id::text AS rid, summary FROM shared.hitl_requests WHERE action='computer.control' AND status='pending' ORDER BY created_at DESC LIMIT 1")
            if rows:
                rid, summary = rows[0]["rid"], rows[0]["summary"]
                break
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(0.3)
    if rid:
        yield {"ui": {"kind": "approval", "connector": "computer.control", "items": [{"name": rid, "why": summary, "status": "3"}]}}
        yield {"delta": "Approve it above to let me start (Esc twice on the PC, or Stop, ends it at any time)."}
    seen, announced, deadline = 0, False, time.time() + 600
    while time.time() < deadline:
        await asyncio.sleep(1.5)
        st = hands.status()
        run, pend, last = st.get("run"), st.get("pending"), st.get("last")
        if run:
            if not announced:
                announced = True
                yield {"delta": "" if auto else "\n\nApproved. Working on your PC now."}
            for ev in (run.get("events") or [])[seen:]:
                k, tx = ev.get("kind"), ev.get("text", "")
                if k in ("blocked", "instant", "confirm", "confirm_result") or (k == "log" and not tx.startswith("turn ")):
                    yield {"delta": f"\n- {tx}"}
            seen = len(run.get("events") or [])
        elif not pend and last and dict(last) != before:   # the run is over and its result has been recorded (not the previous task's)
            yield {"delta": "\n\n" + _hands_line(None, last)}
            return
        if run and run.get("state") not in ("starting", "running"):
            yield {"delta": "\n\n" + _hands_line(run, last)}
            return
    yield {"delta": "\n\nStill going. Ask me for the status any time."}


WEB_INTENT = re.compile(r"\b(book(?:ing)?|tickets?|show ?times?|movies?|flights?|hotels?|train|bus|order|buy|shop(?:ping)?|website|web ?site|browse|google|youtube|bookmyshow|book my show|amazon|flipkart|netflix|swiggy|zomato|go to|visit|search(?: for)?|look ?up|find)\b", re.I)
WEB_NOT = re.compile(r"\b(e-?mails?|gmail|inbox|drive|docs?|documents?|sheets?|files?|notepad|calculator|excel|word|powerpoint|my pc|my computer|settings|remember|memory|remind)\b|\b(what|who|why|how|when|which)\b.*\?$", re.I)


def _web_active():
    try:
        from webagent import agent
        return agent.current()
    except Exception:  # noqa: BLE001
        return None


async def _web_start(text: str) -> AsyncIterator[Event]:
    from webagent import agent
    yield _tool("web", "Browsing for you", "running")
    sess = await agent.start(text)
    async for ev in agent.stream(sess):
        yield ev
    yield _tool("web", "Browsing for you", "ok", sess.state)


async def _web_reply(text: str) -> AsyncIterator[Event]:
    """A message while the web agent is running or waiting for an answer."""
    from webagent import agent
    sess = agent.current()
    if sess is None:
        yield {"delta": "That browsing task has ended."}
        return
    if re.match(r"^\s*(stop|cancel|abort|quit|never ?mind|close)\b", text, re.I):
        await sess.stop("stopped by you")
        yield {"delta": "Stopped. I closed the browser."}
        return
    if sess.state == "asking":
        async for ev in agent.stream(sess, answer=text):
            yield ev
        return
    yield {"delta": f"I'm still working on it (now on {sess.last_url[:70] or 'the first page'}). Say 'stop' to cancel."}


async def _pc_status(_: str) -> AsyncIterator[Event]:
    from hands import service as hands
    st = hands.status()
    if st.get("pending"):
        yield {"delta": f"Waiting for your approval: '{st['pending'].get('task', '')[:80]}'. Approve it in the card above (or the Approvals tab)."}
        return
    yield {"delta": _hands_line(st.get("run"), st.get("last"))}


def _pc_recent() -> bool:
    """True when a PC task is pending/running or ended in the last 15 minutes: only then does 'status?' mean the PC task."""
    import time
    try:
        from hands import service as hands
        st = hands.status()
        r = st.get("run") or st.get("pending") or st.get("last") or {}
        return bool(st.get("run") or st.get("pending") or (r.get("ended") and time.time() - r["ended"] < 900))
    except Exception:  # noqa: BLE001
        return False


async def _pc_stop(_: str) -> AsyncIterator[Event]:
    from hands import service as hands
    yield {"delta": "Stopped." if hands.stop("stopped from chat") else "Nothing is running on your PC."}


def _n(text: str, default: int = 10) -> int:
    m = re.search(r"\b(\d{1,2})\b", text)
    return max(1, min(int(m.group(1)), 30)) if m else default


def _tool(name: str, label: str, status: str, result: str = "") -> Event:
    return {"tool": {"name": name, "label": label, "status": status, **({"result": result[:300]} if result else {})}}


async def _drive_list(text: str) -> AsyncIterator[Event]:
    n = _n(text)
    yield _tool("connect", "Checking Google Drive access", "running")
    st = await connector.ensure("drive")
    if st.get("request"):
        yield _tool("connect", "Checking Google Drive access", "ok", st["request"].get("reason", ""))
        yield {"ui": st["request"]}
        yield {"delta": f"One click: {st['request'].get('reason', 'approve Google access')}. Tap the button above, then I list your files right away."}
        return
    if not st.get("ok"):
        yield _tool("connect", "Checking Google Drive access", "error", str(st.get("detail", "")))
        yield {"delta": str(st.get("detail") or "Drive isn't reachable yet.")[:300]}
        return
    yield _tool("connect", "Checking Google Drive access", "ok", "verified")
    yield _tool("drive_list_recent", f"Listing your {n} latest Drive files", "running")
    from core.services import drive_service
    try:
        files = await asyncio.to_thread(drive_service.list_recent, n)
    except Exception as e:
        yield _tool("drive_list_recent", "Listing Drive files", "error", str(e))
        yield {"delta": f"Drive said no: {str(e)[:200]}"}
        return
    yield _tool("drive_list_recent", f"Listing your {n} latest Drive files", "ok", f"{len(files)} files")
    if not files:
        yield {"delta": "Your Drive has no files I can see."}
        return
    kind = {"application/vnd.google-apps.document": "Doc", "application/vnd.google-apps.spreadsheet": "Sheet", "application/vnd.google-apps.presentation": "Slides",
            "application/vnd.google-apps.folder": "Folder", "application/pdf": "PDF"}
    lines = [f"{i + 1}. {f['name']} ({kind.get(f.get('mimeType', ''), 'File')}, {str(f.get('modifiedTime', ''))[:10]})" for i, f in enumerate(files)]
    yield {"delta": f"Your {len(files)} latest Drive files:\n" + "\n".join(lines)}


LATEST = re.compile(r"\b(latest|newest|most recent(?:ly)?|last (?:updated|modified|edited|changed)|recently (?:updated|modified|edited|changed)|(?:updated|modified|edited) (?:last|most recently)|by date modified)\b", re.I)

# ── Hindi / Hinglish (Roman letters and Devanagari): the same intents, so "chat saaf karo" or "system ki halat" take the fast path too ──
# Added to the English patterns above, never replacing them. Roman words use \b; Devanagari has no word boundaries.
DRIVE_LIST = re.compile(DRIVE_LIST.pattern + r"|\b(dikha(?:o|na)?|naya|nayi|nayee|haal\s+hi|fail|batao|bata)\b|दिखा|नई|नवीनतम|सूची|फाइल|फ़ाइल", re.I)
CLEAR = re.compile(CLEAR.pattern + r"|\b(saaf|saf|mita(?:o|do)?|hata(?:o|do)?)\b.*\b(chat|baat(?:ein|cheet)?|history|messages?)\b|\b(chat|history)\b.*\b(saaf|saf|mita(?:o|do)?|hata(?:o|do)?)\b|चैट.*(साफ|मिटा|हटा)|(साफ|मिटा|हटा).*चैट", re.I)
USAGE = re.compile(USAGE.pattern + r"|\b(kitne?|kitna|kitni)\b.*\b(tokens?|credits?|quota|kharcha|bache|bacha|baki|baaki|use|usage)\b|\b(tokens?|credits?|quota)\b.*\b(kitne?|kitna|bache|bacha|baki|baaki)\b|\b(kaun|kaunsa|konsa)\b.*\b(model|provider)\b|\bkharcha\b|कितने.*(टोकन|क्रेडिट)|कौन.*(मॉडल|प्रोवाइडर)", re.I)
HEALTH = re.compile(HEALTH.pattern + r"|\bsystem\b.*\b(theek|thik|sahi|chal|status|halat|haalat|kaisa|kaise)\b|\b(status|halat|haalat)\b.*\bsystem\b|सिस्टम.*(ठीक|स्टेटस|हालत|चल)|(स्टेटस|हालत).*सिस्टम", re.I)
SMARTER = re.compile(SMARTER.pattern + r"|\b(aur|zyada|zyadah)\s+(smart|powerful|capable)\b|\bkaise\s+(smart|improve)\b|\bkya\s+connect\b|और\s+(स्मार्ट|पावरफुल)", re.I)
LATEST = re.compile(LATEST.pattern + r"|\b(sabse\s+(?:naya|nayi|latest|recent)|nayi|haal\s+hi\s+(?:mein|me)|aakhri|akhri)\b|सबसे\s+नया|नवीनतम|आखिरी|हाल\s+ही", re.I)
OPEN = re.compile(OPEN.pattern + r"|\b(kholo|khol|dikhao|dikha|dekhna|dekho|dekhni)\b|खोलो|दिखाओ|दिखा|देखना|देखो", re.I)
READ = re.compile(READ.pattern + r"|\b(padho|padh|saar|kya\s+likha|kya\s+hai\s+(?:isme|usme|andar))\b|पढ़ो|सारांश|क्या\s+लिखा", re.I)

G_ = "application/vnd.google-apps."
KINDS: list[tuple[re.Pattern, str, list[str]]] = [
    (re.compile(r"\b(word|docx?|google doc|document)\b", re.I), "document", [G_ + "document", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/msword"]),
    (re.compile(r"\b(sheet|spreadsheet|excel|xlsx?|csv)\b", re.I), "spreadsheet", [G_ + "spreadsheet", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/vnd.ms-excel", "text/csv"]),
    (re.compile(r"\b(slides?|presentation|powerpoint|pptx?|deck)\b", re.I), "presentation", [G_ + "presentation", "application/vnd.openxmlformats-officedocument.presentationml.presentation"]),
    (re.compile(r"\bpdfs?\b", re.I), "PDF", ["application/pdf"]),
    (re.compile(r"\b(images?|photos?|pictures?|png|jpe?g)\b", re.I), "image", ["image/png", "image/jpeg", "image/gif", "image/webp"]),
    (re.compile(r"\b(songs?|music|audio|mp3)\b", re.I), "audio file", ["audio/mpeg", "audio/mp4", "audio/wav", "audio/x-wav", "audio/flac", "audio/ogg"]),
    (re.compile(r"\b(videos?|movies?|mp4)\b", re.I), "video", ["video/mp4", "video/quicktime", "video/x-matroska", "video/webm"]),
]


def latest_request(text: str, history=None):
    """('document', [mimes]) when the founder wants the newest file of some type, from this message or (for 'just open it') the last user message that asked."""
    if EMAIL.search(text):
        return None
    for cand in [text] + [str(getattr(h, "content", "")) for h in reversed((history or [])[-6:]) if getattr(h, "role", "") == "user"]:
        if EMAIL.search(cand):
            continue
        if LATEST.search(cand):
            pool = [cand] + [str(getattr(h, "content", "")) for h in reversed((history or [])[-6:]) if getattr(h, "role", "") == "user"]  # no type named here: reuse the one from the earlier request
            kind = next(((label, mimes) for c in pool for rx, label, mimes in KINDS if rx.search(c)), None)
            return kind or ("file", [])
        if cand is text and re.search(r"[A-Za-z0-9]{3,}\s+\w+", text) and not re.fullmatch(r"(?i).{0,60}\b(it|that|this|them|again|here|window|tab)\b.{0,40}", text):
            break  # a new, specific request: do not reuse older history
    return None


async def _google_error(e: Exception, what: str = "Drive") -> AsyncIterator[Event]:
    """Explain a Google failure. The expired-login error becomes a one-click reconnect card, not a raw API dump."""
    from agents import healer
    if healer.classify(str(e))[0] == "google_reauth":
        yield {"ui": connector._oauth_request("google-workspace", "drive", "Your Google sign-in expired. One click to reconnect.")}
        yield {"delta": "Your Google sign-in expired (Google rejected the saved login), so I can't reach Drive or Gmail right now. Tap **Reconnect Google** below, sign in once, and ask me again."}
    else:
        yield {"delta": f"Couldn't reach {what}: {str(e)[:160]}"}


async def _drive_error(e: Exception) -> AsyncIterator[Event]:
    async for ev in _google_error(e, "Drive"):
        yield ev


async def _open_latest(text: str, history=None, open_it: bool = True) -> AsyncIterator[Event]:
    from core.services import drive_service
    label, mimes = latest_request(text, history) or ("file", [])
    yield _tool("open_file", f"Finding your latest {label}", "running")
    q = ("(" + " or ".join(f"mimeType='{m}'" for m in mimes) + ") and " if mimes else "") + "trashed = false and mimeType != 'application/vnd.google-apps.folder'"
    try:
        files = await asyncio.to_thread(drive_service.raw_query, q, 5)
    except Exception as e:
        yield _tool("open_file", f"Finding your latest {label}", "error", str(e))
        async for ev in _drive_error(e):
            yield ev
        return
    if not files:
        yield _tool("open_file", f"Finding your latest {label}", "ok", "none")
        yield {"delta": f"No {label} found in your Drive."}
        return
    f = files[0]
    yield _tool("open_file", f"Finding your latest {label}", "ok", f"{f['name']} ({str(f.get('modifiedTime', ''))[:10]})")
    card = {"src": "drive", "id": f["id"], "name": f["name"], "mime": f.get("mimeType", ""), "modified": f.get("modifiedTime"), "webUrl": f.get("webViewLink")}
    if f.get("size"):
        card["size"] = int(f["size"])
    yield {"ui": {"kind": "file", "connector": "drive", **card, "file_id": f["id"], "open": open_it}}
    yield {"delta": f"Opened {f['name']} (modified {str(f.get('modifiedTime', ''))[:10]})."}


async def _open(text: str, history=None, attachments=None) -> AsyncIterator[Event]:
    m = FILE_NAME.search(text)
    q = (m.group(1).strip() if m else "").strip(" '\"")
    attached = next((a for a in reversed(attachments or []) if getattr(a, "src", "attachment") == "attachment" and getattr(a, "id", None)), None)
    if not q and attached:
        card = {"src": "attachment", "id": attached.id, "name": attached.name, "mime": attached.mime or "application/octet-stream"}
        yield _tool("open_file", f"Opening {attached.name}", "ok", "chat attachment")
        yield {"ui": {"kind": "file", "connector": "attachment", **card, "file_id": attached.id, "open": True}}
        yield {"delta": f"Opened {attached.name}."}
        return
    from core.files import file_service
    if not q and history:  # "just open it": the file named earlier in this conversation
        for h in reversed(history[-8:]):
            mm = FILE_NAME.search(str(getattr(h, "content", "")))
            if mm:
                q = mm.group(1).strip(" '\"")
                break
    if not q:
        yield {"delta": "Which file? Give me a name (or part of it)."}
        return
    yield _tool("open_file", f"Finding {q}", "running")
    try:
        batches = await asyncio.gather(*[asyncio.to_thread(file_service.list, src, q, "", 5) for src in ("drive", "attachment", "local", "storage")], return_exceptions=True)
        hits = [f for batch in batches if not isinstance(batch, Exception) for f in batch if f.mime != "inode/directory"]
        hits.sort(key=lambda f: (not f.name.casefold().startswith(q.casefold()), f.name.casefold()))
    except Exception as e:
        yield _tool("open_file", f"Finding {q}", "error", str(e))
        async for ev in _drive_error(e):
            yield ev
        return
    yield _tool("open_file", f"Finding {q}", "ok", f"{len(hits)} match(es)")
    if not hits:
        yield {"delta": f"No file matching '{q}' in Jazper's available sources."}
        return
    f = hits[0]
    card = f.json()
    alternatives = [x.json() for x in hits[:4]]
    # Do not guess when names collide: the UI card gives the founder one-click
    # choices instead of asking a textual follow-up or opening the wrong file.
    yield {"ui": {"kind": "file", "connector": f.src, **card, "file_id": f.id, "open": len(hits) == 1, "alternatives": alternatives if len(hits) > 1 else []}}
    yield {"delta": f"Opened {f.name}." if len(hits) == 1 else f"I found {len(hits)} matches for {q}; choose one from the file card."}


async def _summarize(text: str, history=None) -> AsyncIterator[Event]:
    """Fetch the document FIRST, then ask the model to summarise the real text (the model never has to find or call a tool, so even a weak one succeeds)."""
    from core.llm.registry import get_router
    from core.llm.types import LLMRequest
    from core.services import drive_service
    m = FILE_NAME.search(text)
    q = (m.group(1).strip(" '\"") if m else "")
    if not q and history:
        for h in reversed(history[-8:]):
            mm = FILE_NAME.search(str(getattr(h, "content", "")))
            if mm:
                q = mm.group(1).strip(" '\"")
                break
    if not q:
        return
    yield _tool("google", f"Reading {q}", "running")
    try:
        hits = await asyncio.to_thread(drive_service.search, q, 3)
        doc = await asyncio.to_thread(drive_service.read_file, hits[0]["id"], 14000) if hits else None
    except Exception as e:
        yield _tool("google", f"Reading {q}", "error", str(e))
        yield {"delta": f"Couldn't read it: {str(e)[:160]}"}
        return
    if not doc or not doc.get("content"):
        yield _tool("google", f"Reading {q}", "error", "nothing")
        yield {"delta": f"I found no readable file called '{q}'."}
        return
    yield _tool("google", f"Reading {doc['name']}", "ok", f"{doc.get('chars', 0)} chars")
    try:
        r = await get_router()
        res = await r.complete(LLMRequest(system="Summarise the document for the founder: 5-8 short bullet points, only facts from the text, no preamble.", messages=[{"role": "user", "content": f"Document '{doc['name']}':\n\n{doc['content']}"}], tier="standard", max_tokens=700))
        yield {"delta": f"**{doc['name']}**\n{res.text.strip()}"}
    except Exception:
        yield {"delta": f"**{doc['name']}** (summary model unavailable, start of the text):\n{doc['content'][:700]}"}


async def _clear(text: str) -> AsyncIterator[Event]:
    low = text.lower()
    m = re.search(r"older than (\d+) days?", low)
    scope = f"older_than_days:{m.group(1)}" if m else "all" if (re.search(r"\b(all|whole|entire|everything)\b", low) and not re.search(r"\b(above|before|up to)\b", low)) else "before_now"
    from core.language import detect
    lang = detect(text)
    days = scope.split(":")[1] if ":" in scope else ""
    labels = {
        "english": {"before_now": "Delete everything above this line?", "all": "Delete this whole chat?", "days": f"Delete messages older than {days} days?"},
        "hinglish": {"before_now": "Is line ke upar sab kuch delete kar du?", "all": "Poori chat delete kar du?", "days": f"{days} din se purane messages delete kar du?"},
        "hindi": {"before_now": "इस लाइन के ऊपर सब कुछ हटा दूँ?", "all": "पूरी चैट हटा दूँ?", "days": f"{days} दिन से पुराने संदेश हटा दूँ?"},
    }[lang]
    confirm = {"english": "Tap delete to confirm (you can undo).", "hinglish": "Confirm karne ke liye delete dabao (undo ho sakta hai).",
               "hindi": "पुष्टि के लिए डिलीट दबाएँ (वापस लाया जा सकता है)।"}[lang]
    label = labels.get(scope) or labels["days"]
    yield {"ui": {"kind": "confirm", "connector": "chat", "action": "clear_chat", "scope": scope, "label": label}}
    yield {"delta": confirm}


async def _usage(_: str) -> AsyncIterator[Event]:
    from agents import jasper_tools
    yield _tool("llm_status", "Checking model usage", "running")
    raw = await jasper_tools.run_tool("llm_status", {}, "jasper")
    try:
        d = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        yield {"delta": str(raw)[:400]}
        return
    yield _tool("llm_status", "Checking model usage", "ok")
    t = d["today"]
    chain = ", ".join(dict.fromkeys(d["chains"].get("standard", [])))
    top = ", ".join(f"{m['k']} ({int(m['tokens'] or 0) // 1000}k)" for m in d["by_model"][:3] if m["k"] not in ("stub", "fixed", "exact"))
    down = d.get("breaker_open_seconds_left")
    budgets = "no daily cap set" if not d.get("budgets") else "caps: " + ", ".join(f"{b['scope']} {b['daily_hard']}" for b in d["budgets"])
    yield {"delta": (f"Today: {t['calls']} calls, {(t['input_tokens'] + t['output_tokens']) // 1000}k tokens, ${t['cost_usd'] or 0:.2f}. {budgets}.\n"
                     f"Serving order: {chain}.\nTop: {top}." + (f"\nCooling down: {down}" if down else ""))}


async def _health(text: str) -> AsyncIterator[Event]:
    from agents import jasper_tools
    from core.language import detect
    yield _tool("system_status", "Checking the system", "running")
    raw = await jasper_tools.run_tool("system_status", {}, "jasper")
    d = json.loads(raw) if isinstance(raw, str) else raw
    yield _tool("system_status", "Checking the system", "ok")
    bad = [f"{k}: {v}" for k, v in d["checks"].items() if v.startswith("FAIL")]
    names = [c["id"] for c in d["connectors"] if c["connected"]]
    try:  # Google connects on demand, so judge it by the real saved login, not by whether a tool process happens to be running
        if "google-workspace" not in names and await connector._google_accounts():
            names.append("google-workspace")
    except Exception:
        pass
    conn = ", ".join(names)
    lang = detect(text)
    if lang == "hindi":
        head = "सब ठीक है। " if not bad else "समस्याएँ: " + "; ".join(bad) + "। "
        tail = f"जुड़े हुए: {conn}।" if conn else "अभी कोई कनेक्टर जुड़ा नहीं है।"
    elif lang == "hinglish":
        head = "Sab theek hai. " if not bad else "Problems: " + "; ".join(bad) + ". "
        tail = f"Connected: {conn}." if conn else "Abhi koi connector connected nahi hai."
    else:
        head = "All good. " if not bad else "Problems: " + "; ".join(bad) + ". "
        tail = f"Connected: {conn}." if conn else "No connectors are connected right now."
    yield {"delta": head + tail}


async def _smarter(_: str) -> AsyncIterator[Event]:
    items = await connector.recommendations()
    yield {"ui": {"kind": "suggestions", "items": items}}
    todo = [i for i in items if i["connectable"] and i["status"] != "connected"][:3]
    yield {"delta": "Fastest upgrades: " + "; ".join(f"{i['name']} ({i['why'].split(':')[0][:60]})" for i in todo) + ". Tap Connect on the cards."}


def recent_has_file(history) -> bool:
    return any(FILE_NAME.search(str(getattr(h, "content", ""))) for h in (history or [])[-8:])


async def _summarize_or_chat(text: str, history=None) -> AsyncIterator[Event]:
    got = False
    async for ev in _summarize(text, history):
        got = True
        yield ev
    if not got:
        yield {"delta": "Which file should I read? Give me its name."}


def match(slug: str, text: str, history=None, attachments=None):
    """Returns an async-generator factory for a known intent, else None. Only Jasper and Connector use fast paths."""
    if slug not in ("jasper", "connector"):
        return None
    t = text.strip()
    if len(t) > 400:
        return None
    if _web_active():
        return lambda: _web_reply(t)
    if WEB_INTENT.search(t) and not WEB_NOT.search(t) and len(t.split()) >= 3:
        return lambda: _web_start(t)
    if PC_STOP.search(t):
        return lambda: _pc_stop(t)
    if PC_STATUS.search(t) and _pc_recent():
        return lambda: _pc_status(t)
    if PC_TASK.search(t) and not re.search(r"\b(e-?mails?|gmail|drive|doc(ument)?s?|sheets?|files?)\b", t, re.I):
        return lambda: _pc(t)
    try:  # content questions about mail/Drive: answered from the local index when it is on, fresh and has hits; live state questions are untouched
        from knowledge import fast as _kfast
        k = _kfast.match(t)
        if k:
            return k
    except Exception:  # noqa: BLE001 - the index must never break chat
        pass
    if EMAIL.search(t) and not (CLEAR.search(t) or USAGE.search(t) or HEALTH.search(t) or SMARTER.search(t)):
        from agents import email_fast
        if email_fast.is_read_request(t):  # answered from the REAL mailbox (the model must never invent emails)
            return lambda: email_fast.run(t, history)
        return None  # writing/sending/deleting: the normal approval-gated tool loop, never the Drive shortcuts
    recent = " ".join(str(getattr(h, "content", "")) for h in (history or [])[-6:] if getattr(h, "role", "") == "user")
    prior_latest = any(LATEST.search(str(getattr(h, "content", ""))) for h in (history or [])[-6:] if getattr(h, "role", "") == "user")
    wants_open = OPEN.search(t) or re.search(r"(get|find|fetch|give)", t, re.I) or (prior_latest and LATEST.search(t))  # a complaint like 'these are not the latest' re-runs the search
    if wants_open and not READ.search(t) and latest_request(t, history) and not attachments and not re.search(r"(names?|list|files|d+)", t, re.I):
        return lambda: _open_latest(t, history)
    if APPROVED.search(t) or (re.search(r"i approved google", t, re.I) and DRIVE.search(recent)) or (DRIVE.search(t) and DRIVE_LIST.search(t) and not re.search(r"\b(create|write|upload|share|delete|trash|move|rename|edit)\b", t, re.I)):
        return lambda: _drive_list(t)
    if READ.search(t) and (FILE_NAME.search(t) or re.search(r"\b(it|that|this|the doc|the file)\b", t, re.I)) and not re.search(r"\b(drive files|my files)\b", t, re.I) and (recent_has_file(history) or FILE_NAME.search(t)):
        return lambda: _summarize_or_chat(t, history)
    if OPEN.search(t) and (FILE_NAME.search(t) or re.search(r"\b(it|that|this)\b", t, re.I)) and not READ.search(t) and re.search(r"\b(file|doc|document|sheet|spreadsheet|pdf|song|audio|video|slides|presentation|it|that)\b", t, re.I):
        return lambda: _open(t, history, attachments)
    if CLEAR.search(t):
        return lambda: _clear(t)
    if USAGE.search(t):
        return lambda: _usage(t)
    if HEALTH.search(t):
        return lambda: _health(t)
    if SMARTER.search(t):
        return lambda: _smarter(t)
    return None
