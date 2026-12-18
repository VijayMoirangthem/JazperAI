"use client";

import { useState } from "react";
import { useApi } from "@/lib/swr";
import { MousePointerClick, Square, ShieldAlert } from "lucide-react";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const base = `${API}/api/hands`;

interface Ev { t: number; kind: string; text: string }
interface RunInfo { id?: string; task: string; state: string; status?: string; summary?: string; error?: string | null; actions?: number; turns?: number; awaiting?: { line: string; reason: string } | null; events?: Ev[] }
interface Settings {
  enabled: boolean; vision_model: string; decider_model: string; consented: string[]; phone_start: boolean; daily_cap: number;
  max_turns: number; max_seconds: number; max_actions: number; never_titles: string[]; vision_provider: string;
}
interface Status { available: boolean; unavailable_reason: string; settings: Settings; runs_today: number; run: RunInfo | null; pending: RunInfo | null; last: RunInfo | null; ready_to_start: boolean; readiness: Ready[] }
interface Ready { id: string; label: string; ok: boolean; fix: string; detail?: string }
interface TestRes { pin: string; verdict: string; seconds_per_turn: number; landed?: string; hit?: boolean }
interface ModelRow { pin: string; provider: string; model: string; may_read_images: boolean; free: boolean; last_test: TestRes | null }
interface PastRun { id: string; when: number; result: string | null; seconds: number | null; commands: number | null; model: string | null }

async function send(method: string, path: string, body?: unknown): Promise<{ ok: boolean; text: string }> {
  const r = await fetch(`${base}${path}`, { method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  let text = "";
  try { const j = await r.json(); text = typeof j.detail === "string" ? j.detail : ""; } catch { /* no body */ }
  return { ok: r.ok, text };
}

/** Control my PC (Jazper Hands): switch, model + consent, start/stop, live log, per-app notes, history. Off by default. */
export function HandsPanel() {
  const { data: st, refresh } = useApi<Status>(`${base}/status`, { ttl: 1000, poll: 2000 });
  const { data: runs } = useApi<{ runs: PastRun[] }>(`${base}/runs`, { ttl: 5000, poll: 15000 });
  const { data: notes, refresh: refreshNotes } = useApi<{ notes: Record<string, string[]> }>(`${base}/app-notes`, { ttl: 5000, poll: false });
  const { data: mlist, refresh: refreshModels } = useApi<{ models: ModelRow[] }>(`${base}/models`, { ttl: 30000, poll: false });
  const [testing, setTesting] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [msg, setMsg] = useState("");
  const [task, setTask] = useState("");
  const [model, setModel] = useState("");
  const [never, setNever] = useState("");
  const [noteApp, setNoteApp] = useState("");
  const [noteLine, setNoteLine] = useState("");

  const s = st?.settings;
  const active = !!st && (!!st.pending || (!!st.run && ["starting", "running"].includes(st.run.state)));
  const shown = st?.run ?? st?.pending ?? st?.last ?? null;
  const act = async (fn: () => Promise<{ ok: boolean; text: string }>, ok: string) => {
    const r = await fn();
    setMsg(r.ok ? ok : r.text || "That did not work");
    await refresh();
  };

  return (
    <div className="max-w-3xl space-y-6 p-6">
      <div className="flex items-center gap-3"><MousePointerClick size={20} /><h2 className="text-lg font-semibold">Control my PC</h2>{msg && <span className="text-xs opacity-70">{msg}</span>}</div>

      <div className="rounded border border-white/10 p-3 text-xs opacity-80 space-y-1">
        <div className="flex items-center gap-2 font-semibold"><ShieldAlert size={14} /> What this does</div>
        <div>While a task you approved runs, Jazper takes pictures of your whole screen and sends them to the cloud model chosen below, then uses the mouse and keyboard. Pictures are never saved. It never captures or types into password managers, banking or payment pages, or Jazper's approval screens. Esc twice, the Stop button, or touching the mouse or keyboard stops it.</div>
      </div>

      {st?.readiness && (
        <div className="rounded border border-white/10 p-3 text-sm space-y-1">
          <div className="text-xs uppercase opacity-60">Setup checklist</div>
          {st.readiness.map((r) => (
            <div key={r.id} className="flex gap-2"><span>{r.ok ? "✅" : "⬜"}</span><span>{r.label}{!r.ok && <span className="opacity-60"> — {r.detail || r.fix}</span>}</span></div>
          ))}
        </div>
      )}

      {st && !st.available && <div className="rounded border border-amber-500/40 p-3 text-sm">{st.unavailable_reason}</div>}

      {s && (
        <div className="space-y-3 text-sm">
          <label className="flex items-center gap-2"><input type="checkbox" checked={s.enabled} onChange={(e) => act(() => send("PUT", "/settings", { enabled: e.target.checked }), e.target.checked ? "On" : "Off")} /> Allow Jazper to control this PC (off by default)</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={s.phone_start} onChange={(e) => act(() => send("PUT", "/settings", { phone_start: e.target.checked }), "Saved")} /> The phone may ask Jazper to start a task (you still approve it on the phone)</label>

          <div className="space-y-2">
            <div className="text-xs uppercase opacity-60">Model that reads the screen</div>
            <div className="text-xs opacity-70">Jazper lists the models your keys can reach. <b>Test</b> draws a made-up window (none of your screen) and sends only that picture to the model, then checks where it clicks and how fast. A test makes about 3 calls; paid models cost a few cents.</div>
            <div className="max-h-56 overflow-auto rounded border border-white/10">
              {(mlist?.models ?? []).filter((m) => showAll || m.may_read_images).map((m) => {
                const t = m.last_test;
                const chosen = s.vision_model === m.pin;
                return (
                  <div key={m.pin} className={`flex items-center gap-2 px-2 py-1 text-xs ${chosen ? "bg-white/10" : ""}`}>
                    <span className="flex-1 font-mono">{m.pin}{m.free ? " (free)" : ""}</span>
                    {t && <span className={t.verdict.startsWith("good") || t.verdict.startsWith("accurate") ? "text-green-400" : "text-amber-400"}>{t.verdict} · {t.seconds_per_turn}s/turn</span>}
                    <button className="rounded bg-white/10 px-2 py-0.5 disabled:opacity-40" disabled={!!testing}
                      onClick={async () => { setTesting(m.pin); setMsg("Testing " + m.pin + " ..."); const r = await send("POST", "/test-model", { pin: m.pin }); setTesting(""); setMsg(r.ok ? "Test finished" : r.text || "Test failed"); await refreshModels(); await refresh(); }}>{testing === m.pin ? "Testing…" : "Test"}</button>
                    <button className="rounded bg-indigo-600 px-2 py-0.5 disabled:opacity-40" disabled={chosen} onClick={() => act(() => send("PUT", "/settings", { vision_model: m.pin }), "Model chosen")}>{chosen ? "Chosen" : "Use"}</button>
                  </div>
                );
              })}
              {(mlist?.models ?? []).length === 0 && <div className="p-2 text-xs opacity-60">No provider with a key and models found. Add one in AI Providers.</div>}
            </div>
            <label className="flex items-center gap-2 text-xs opacity-70"><input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Also show models that probably cannot read pictures</label>
            {s.vision_model && <div className="text-xs opacity-70">Now: <span className="font-mono">{s.vision_model}</span></div>}
            <div className="flex gap-2">
              <input className="flex-1 rounded bg-white/5 px-2 py-1 font-mono text-xs" placeholder="or type provider:model" value={model} onChange={(e) => setModel(e.target.value)} />
              <button className="rounded bg-white/10 px-3 text-xs" onClick={() => act(() => send("PUT", "/settings", { vision_model: model }), "Model saved")} disabled={!model.includes(":")}>Save</button>
            </div>
          </div>

          {s.vision_provider && (
            <label className="flex items-start gap-2 rounded border border-white/10 p-2">
              <input type="checkbox" className="mt-1" checked={s.consented.includes(s.vision_provider)} onChange={(e) => act(() => send("PUT", "/consent", { provider: s.vision_provider, allowed: e.target.checked }), "Saved")} />
              <span>I allow <b>{s.vision_provider}</b> to see pictures of my screen while a task I approved is running.</span>
            </label>
          )}

          <div className="grid grid-cols-2 gap-2 text-xs">
            {([["daily_cap", "Tasks per day"], ["max_turns", "Planning turns per task"], ["max_seconds", "Seconds per task"], ["max_actions", "Actions per task"]] as const).map(([k, label]) => (
              <label key={k} className="flex items-center justify-between gap-2">{label}
                <input type="number" className="w-20 rounded bg-white/5 px-2 py-1" defaultValue={s[k]} onBlur={(e) => act(() => send("PUT", "/settings", { [k]: Number(e.target.value) }), "Saved")} />
              </label>
            ))}
          </div>

          <div className="space-y-1">
            <div className="text-xs uppercase opacity-60">Extra window-title words that are never captured or typed into</div>
            <div className="flex gap-2">
              <input className="flex-1 rounded bg-white/5 px-2 py-1 text-xs" placeholder={s.never_titles.join(", ") || "e.g. payroll, tax"} value={never} onChange={(e) => setNever(e.target.value)} />
              <button className="rounded bg-white/10 px-3 text-xs" onClick={() => act(() => send("PUT", "/settings", { never_titles: never.split(",").map((x) => x.trim()).filter(Boolean) }), "Saved")}>Save list</button>
            </div>
          </div>
        </div>
      )}

      <div className="space-y-2">
        <div className="text-xs uppercase opacity-60">Task ({st?.runs_today ?? 0}/{s?.daily_cap ?? 20} today)</div>
        <div className="flex gap-2">
          <input className="flex-1 rounded bg-white/5 px-2 py-1 text-sm" placeholder="What should Jazper do on this PC?" value={task} maxLength={1000} onChange={(e) => setTask(e.target.value)} disabled={active} />
          <button className="rounded bg-indigo-600 px-3 text-sm disabled:opacity-40" disabled={active || !task.trim() || !st?.ready_to_start} onClick={() => act(async () => { const r = await send("POST", "/start", { task }); if (r.ok) setTask(""); return r; }, "Asked. Approve it in Approvals.")}>Ask to start</button>
          <button className="flex items-center gap-1 rounded bg-red-600 px-3 text-sm disabled:opacity-40" disabled={!active} onClick={() => act(() => send("POST", "/stop"), "Stopped")}><Square size={12} /> Stop</button>
        </div>
        {st && !st.ready_to_start && <div className="text-xs opacity-60">To start: switch it on, choose the model and allow its provider above.</div>}
      </div>

      {shown && (
        <div className="space-y-1 rounded border border-white/10 p-3">
          <div className="text-sm font-semibold">{shown.task}</div>
          <div className="text-xs opacity-70">{shown.state}{shown.summary ? ` — ${shown.summary}` : ""}{shown.error ? ` — ${shown.error}` : ""}{shown.actions ? ` · ${shown.actions} actions` : ""}</div>
          {shown.awaiting && <div className="text-xs text-amber-400">Waiting for your approval: {shown.awaiting.line}</div>}
          <div className="max-h-48 space-y-0.5 overflow-auto font-mono text-[11px] opacity-70">{(shown.events ?? []).slice(-30).map((e, i) => <div key={i}>{e.text}</div>)}</div>
        </div>
      )}

      <div className="space-y-2">
        <div className="text-xs uppercase opacity-60">Notes for an app (shown to the model while that app is in front)</div>
        <div className="flex gap-2">
          <input className="w-32 rounded bg-white/5 px-2 py-1 text-xs" placeholder="app, e.g. excel" value={noteApp} onChange={(e) => setNoteApp(e.target.value)} />
          <input className="flex-1 rounded bg-white/5 px-2 py-1 text-xs" placeholder="tip, e.g. save as .xlsx with ctrl+s" value={noteLine} maxLength={200} onChange={(e) => setNoteLine(e.target.value)} />
          <button className="rounded bg-white/10 px-3 text-xs" disabled={!noteApp.trim() || !noteLine.trim()} onClick={async () => { const r = await send("POST", "/app-notes", { app: noteApp, line: noteLine }); setMsg(r.ok ? "Note added" : r.text); setNoteLine(""); await refreshNotes(); }}>Add</button>
        </div>
        {Object.entries(notes?.notes ?? {}).map(([app, lines]) => (
          <div key={app} className="text-xs"><b>{app}</b> <button className="ml-2 opacity-60 underline" onClick={async () => { await fetch(`${base}/app-notes?app=${encodeURIComponent(app)}`, { method: "DELETE" }); await refreshNotes(); }}>remove all</button>
            <ul className="ml-4 list-disc opacity-80">{lines.map((l, i) => <li key={i}>{l}</li>)}</ul></div>
        ))}
      </div>

      <div className="space-y-1">
        <div className="text-xs uppercase opacity-60">Recent tasks</div>
        {(runs?.runs ?? []).length === 0 && <div className="text-xs opacity-50">none yet</div>}
        {(runs?.runs ?? []).map((r) => (
          <div key={r.id} className="flex justify-between text-xs"><span>{new Date(r.when * 1000).toLocaleString()} · {r.result ?? "no result"}</span><span className="opacity-60">{r.seconds != null ? `${r.seconds.toFixed(0)} s` : ""} {r.commands != null ? `· ${r.commands} cmds` : ""}</span></div>
        ))}
      </div>
    </div>
  );
}
