import type { HandsStatus, HandsRunInfo } from '@/api/types';

/** The one sentence at the top of the Control my PC screen. */
export function handsSummary(s: HandsStatus | null): string {
  if (!s) return '';
  if (!s.available) return s.unavailable_reason || 'Not available on this PC.';
  if (s.pending) return 'Waiting for your approval. Open the Approvals tab.';
  if (s.run) return runLine(s.run);
  if (!s.enabled) return 'Off. Switch it on from the Jazper desktop app (Settings > Control my PC).';
  if (!s.phone_start) return 'Starting from the phone is switched off in the desktop settings.';
  if (!s.ready_to_start) return 'Not set up yet: choose the screen-reading model and allow it in the desktop app.';
  return `Ready. Your screen is shown to ${s.screen_goes_to} only while a task you approved is running. ${s.runs_today}/${s.daily_cap} tasks used today.`;
}

export function runLine(r: HandsRunInfo): string {
  const acts = r.actions ? `, ${r.actions} action${r.actions === 1 ? '' : 's'}` : '';
  switch (r.state) {
    case 'starting':
      return 'Starting up…';
    case 'running':
      return r.awaiting ? `Waiting for you: ${r.awaiting.line}` : `Working${acts}…`;
    case 'done':
      return `Finished${acts}${r.summary ? `: ${r.summary}` : ''}`;
    case 'stopped':
      return `Stopped${r.summary ? `: ${r.summary}` : ''}`;
    case 'failed':
      return `Did not work${r.error ? `: ${r.error}` : r.summary ? `: ${r.summary}` : ''}`;
    default:
      return r.state;
  }
}

export function isActive(s: HandsStatus | null): boolean {
  return !!s && (!!s.pending || (!!s.run && ['starting', 'running'].includes(s.run.state)));
}

export function canStart(s: HandsStatus | null, task: string): boolean {
  return !!s && s.available && s.ready_to_start && !isActive(s) && task.trim().length > 0 && task.length <= 1000;
}
