import type { RuleOffer, StandingRule } from '@/api/types';

/** What the approval card offers, in plain words. */
export function offerText(o: RuleOffer): string {
  const what = o.action === 'file.share' ? `Share files (view only) with ${o.address}` : `Email ${o.address}`;
  return `${what} without asking, for ${o.days} days (at most ${o.daily_cap} a day)`;
}

export function expiryText(ts: number, now: number = Date.now()): string {
  const days = Math.ceil((ts * 1000 - now) / 86_400_000);
  if (days <= 0) return 'expires today';
  return days === 1 ? 'expires tomorrow' : `expires in ${days} days`;
}

export function usageText(r: StandingRule): string {
  const today = `${r.uses_today} of ${r.daily_cap} used today`;
  return r.uses_total === 0 ? `Not used yet. ${today}` : `Used ${r.uses_total} time${r.uses_total === 1 ? '' : 's'}. ${today}`;
}
