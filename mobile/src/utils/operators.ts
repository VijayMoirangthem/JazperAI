import type { OperatorItem } from '@/api/types';

/** One short line for an operator row: what state it is in and what the last run did. */
export function operatorStatus(o: OperatorItem, now: number = Date.now()): string {
  if (o.error) return `Rejected: ${o.error}`;
  if (o.paused) return o.paused_reason ? `Paused: ${o.paused_reason}` : 'Paused';
  if (!o.enabled) return 'Off (switch it on in its file on your PC)';
  const r = o.last_run;
  if (!r) return 'Not run yet';
  const mins = Math.max(0, Math.round((now - r.started * 1000) / 60000));
  const when = mins < 2 ? 'just now' : mins < 90 ? `${mins} min ago` : `${Math.round(mins / 60)} h ago`;
  return r.ok ? `Last run ${when}: ok` : `Last run ${when} failed${r.error ? `: ${r.error}` : ''}`;
}

export function canPause(o: OperatorItem): boolean {
  return !o.error && o.enabled && !o.paused;
}

export function canResume(o: OperatorItem): boolean {
  return !o.error && o.paused === true;
}
