import type { BoundaryFlow, BoundaryReport } from '@/api/types';

/** One plain sentence for the top of the screen. */
export function boundarySummary(report: BoundaryReport | null): string {
  if (!report) return '';
  const { sending_now: n, warnings: w } = report.summary;
  if (n === 0) return 'Nothing is leaving your PC right now.';
  const services = n === 1 ? '1 service receives' : `${n} services receive`;
  return w > 0 ? `${services} your data. ${w} of them get the content of what you say or write.` : `${services} some of your data.`;
}

export function statusLabel(f: BoundaryFlow): string {
  if (f.status === 'active') return f.id.startsWith('local:') ? 'On this PC' : 'Sending';
  if (f.status === 'configured') return 'Ready, not sending';
  return 'Off';
}

export type BoundaryTone = 'warn' | 'notice' | 'ok' | 'muted';

export function toneOf(f: BoundaryFlow): BoundaryTone {
  if (f.status === 'off') return 'muted';
  if (f.id.startsWith('local:')) return 'ok';
  if (f.risk === 'warn') return 'warn';
  if (f.risk === 'notice') return 'notice';
  return 'ok';
}

/** Cloud flows first (warn, notice), then local/off; keeps the server order inside each group. */
export function sortFlows(flows: BoundaryFlow[]): BoundaryFlow[] {
  const rank = (f: BoundaryFlow) => ({ warn: 0, notice: 1, ok: 2, muted: 3 })[toneOf(f)];
  return flows.map((f, i) => ({ f, i })).sort((a, b) => rank(a.f) - rank(b.f) || a.i - b.i).map((x) => x.f);
}
