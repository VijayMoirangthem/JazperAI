import type { DigestItem } from '@/api/types';
import type { Message } from '@/db/chat';

export const LANGUAGES: { id: 'english' | 'hinglish' | 'hindi'; label: string }[] = [
  { id: 'english', label: 'English' },
  { id: 'hinglish', label: 'Hinglish' },
  { id: 'hindi', label: 'हिंदी' },
];

export function kindLabel(kind: string): string {
  return kind === 'evening' ? 'Evening wrap-up' : 'Morning briefing';
}

/** "07:30" -> minutes since midnight (null when it is not a valid time). */
export function parseTime(t: string): number | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(t.trim());
  if (!m) return null;
  const h = Number(m[1]);
  const min = Number(m[2]);
  return h < 24 && min < 60 ? h * 60 + min : null;
}

export function formatTime(minutes: number): string {
  const m = ((Math.round(minutes) % 1440) + 1440) % 1440;
  return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
}

/** Move a time by `delta` minutes, wrapping past midnight (the +/- buttons on the settings screen). */
export function stepTime(t: string, delta: number): string {
  const cur = parseTime(t);
  return formatTime((cur ?? 0) + delta);
}

/** A chat-message shape for the speech engine, so the digest is read aloud with the same voices and pipelining as a reply. */
export function asSpokenMessage(d: DigestItem): Message {
  return { id: -d.id, bot_slug: 'jasper', role: 'assistant', from_slug: 'jasper', text: d.text, ts: Math.floor(Date.parse(d.created_at) / 1000) || 0, status: 'done' } as Message;
}

export function whenText(iso: string, now: number = Date.now()): string {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return '';
  const mins = Math.round((now - t) / 60000);
  if (mins < 2) return 'just now';
  if (mins < 90) return `${mins} min ago`;
  const hrs = Math.round(mins / 60);
  return hrs < 36 ? `${hrs} h ago` : `${Math.round(hrs / 24)} days ago`;
}
