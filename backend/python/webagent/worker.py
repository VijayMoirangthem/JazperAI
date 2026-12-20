"""Browser worker: a separate process that owns a visible Chrome (Playwright sync API) and answers JSON-line commands on stdin/stdout.

A separate process because Playwright needs a Windows event loop with subprocess support, which the API server's loop does not have.
Commands: open, snapshot, click, type, select, press, scroll, back, wait, close. Elements are numbered by `snapshot` and addressed by that number.
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

SNAP_JS = r"""
() => {
  const sel = 'a[href], button, input, select, textarea, summary, [role=button], [role=link], [role=tab], [role=option], [role=menuitem], [role=checkbox], [role=radio], [onclick], [tabindex]:not([tabindex="-1"])';
  const out = []; let n = 0; const seen = new Set(); window.__jel = [];
  const vh = window.innerHeight, vw = window.innerWidth;
  let modal = null;
  const mid = document.elementFromPoint(vw / 2, vh / 2);
  for (let e = mid; e && e !== document.body && e !== document.documentElement; e = e.parentElement) {
    const st = getComputedStyle(e), r = e.getBoundingClientRect();
    if ((st.position === 'fixed' || st.position === 'absolute') && r.width > vw * 0.25 && r.height > vh * 0.25 && (parseInt(st.zIndex) || 0) >= 5) modal = e;
  }
  let nodes = Array.from(document.querySelectorAll(sel));
  if (modal) { const inside = nodes.filter(e => modal.contains(e)); if (inside.length) nodes = inside; else modal = null; }   // a popup (city picker, login) is open: only it can be clicked
  const covered = (e) => { const r = e.getBoundingClientRect(); const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    if (cx < 0 || cy < 0 || cx > vw || cy > vh) return false; const t = document.elementFromPoint(cx, cy); return !!t && !(t === e || e.contains(t) || t.contains(e)); };
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 4 && r.height > 4 && s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity) > 0.05; };
  const inView = (e) => { const r = e.getBoundingClientRect(); return r.bottom > 0 && r.top < vh * 1.5 && r.right > 0 && r.left < vw; };
  nodes.sort((a, b) => (inView(b) - inView(a)));
  for (const e of nodes) {
    if (n >= 90) break;
    if (!vis(e) || seen.has(e) || covered(e)) continue; seen.add(e);
    let label = (e.getAttribute('aria-label') || e.innerText || e.value || e.placeholder || e.title || e.alt || '').replace(/\s+/g, ' ').trim().slice(0, 70);
    const tag = e.tagName.toLowerCase(); const type = e.getAttribute('type') || '';
    if (!label && tag === 'a') label = (e.getAttribute('href') || '').slice(0, 60);
    if (!label && tag === 'input') label = e.name || e.id || type;
    if (!label) continue;
    window.__jel.push(e);
    const o = { i: n, t: tag + (type ? ':' + type : ''), l: label };
    if (tag === 'select') o.opts = Array.from(e.options).slice(0, 25).map(x => x.text.trim());
    if (tag === 'input' || tag === 'textarea') o.v = (e.value || '').slice(0, 40);
    if (e.disabled) o.disabled = true;
    if (!inView(e)) o.off = true;
    out.push(o); n++;
  }
  const text = (modal ? modal.innerText : (document.body ? document.body.innerText : '')).replace(/\n{3,}/g, '\n\n').slice(0, 3500);
  return { modal: !!modal, url: location.href, title: document.title, elements: out, text, scrollY: Math.round(window.scrollY), height: document.body ? document.body.scrollHeight : 0 };
}
"""


def main() -> None:
    profile = Path(sys.argv[1])
    profile.mkdir(parents=True, exist_ok=True)
    pw = sync_playwright().start()
    ctx = None
    for channel in ("chrome", "msedge", None):
        try:
            kw = {"channel": channel} if channel else {}
            ctx = pw.chromium.launch_persistent_context(str(profile), headless=False, viewport={"width": 1366, "height": 800}, args=["--disable-blink-features=AutomationControlled"], **kw)
            break
        except Exception:  # noqa: BLE001
            continue
    if ctx is None:
        print(json.dumps({"id": 0, "ok": False, "error": "no browser could be started"}), flush=True)
        return
    state = {"page": ctx.pages[0] if ctx.pages else ctx.new_page()}

    def page():
        pages = [p for p in ctx.pages if not p.is_closed()]
        if pages and state["page"].is_closed():
            state["page"] = pages[-1]
        elif len(pages) > 1 and state["page"] is not pages[-1] and pages[-1].url not in ("about:blank", ""):
            state["page"] = pages[-1]   # a click opened a new tab: follow it
        return state["page"]

    def el(p, i):
        h = p.evaluate_handle("i => (window.__jel || [])[i] || null", int(i)).as_element()
        if h is None:
            raise ValueError("that element is gone; the page changed")
        return h

    def settle(p, ms=900):
        try:
            p.wait_for_load_state("domcontentloaded", timeout=6000)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(ms / 1000)

    print(json.dumps({"id": 0, "ok": True, "data": "ready"}), flush=True)
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        rid, cmd = req.get("id"), req.get("cmd")
        try:
            p = page()
            if cmd == "open":
                p.goto(req["url"], wait_until="domcontentloaded", timeout=30000)
                settle(p)
                data = "ok"
            elif cmd == "snapshot":
                data = page().evaluate(SNAP_JS)
            elif cmd == "click":
                loc = el(p, req["i"])
                try:
                    loc.scroll_into_view_if_needed(timeout=2000)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    loc.click(timeout=3500)
                except Exception:  # noqa: BLE001 - covered by an overlay or animating: click it through the page instead
                    loc.evaluate("e => e.click()")
                settle(page())
                data = "clicked"
            elif cmd == "type":
                loc = el(p, req["i"])
                try:
                    loc.click(timeout=3000)
                except Exception:  # noqa: BLE001
                    loc.evaluate("e => e.focus()")
                try:
                    loc.fill("", timeout=3000)
                except Exception:  # noqa: BLE001 - a custom (contenteditable) field: select all and overwrite
                    p.keyboard.press("Control+A")
                p.keyboard.type(req["text"], delay=30)
                if req.get("enter"):
                    p.keyboard.press("Enter")
                    settle(page())
                data = "typed"
            elif cmd == "select":
                loc = el(p, req["i"])
                loc.select_option(label=req["value"], timeout=4000)
                settle(p, 500)
                data = "selected"
            elif cmd == "press":
                p.keyboard.press(req["key"])
                settle(page(), 600)
                data = "pressed"
            elif cmd == "scroll":
                p.mouse.wheel(0, int(req.get("dy", 600)))
                time.sleep(0.5)
                data = "scrolled"
            elif cmd == "back":
                p.go_back(timeout=8000)
                settle(p)
                data = "back"
            elif cmd == "wait":
                time.sleep(min(float(req.get("ms", 1000)), 8000) / 1000)
                data = "waited"
            elif cmd == "close":
                print(json.dumps({"id": rid, "ok": True, "data": "bye"}), flush=True)
                break
            else:
                raise ValueError("unknown command")
            print(json.dumps({"id": rid, "ok": True, "data": data}), flush=True)
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"id": rid, "ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}), flush=True)
    try:
        ctx.close()
        pw.stop()
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    main()
