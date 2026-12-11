import type { IndexStatus } from '@/api/types';

export function agoText(seconds: number | null): string {
  if (seconds === null) return 'never';
  if (seconds < 90) return 'just now';
  if (seconds < 5400) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 172800) return `${Math.round(seconds / 3600)} h ago`;
  return `${Math.round(seconds / 86400)} days ago`;
}

/** One sentence about the whole index. */
export function indexSummary(s: IndexStatus | null): string {
  if (!s) return '';
  if (!s.enabled) return 'Off. Jasper asks Gmail and Drive directly each time.';
  if (s.total_documents === 0) return 'On. The first copy is being built; this takes a few passes (10 minutes apart).';
  const mail = s.sources.gmail;
  if (mail?.error === 'reauth') return 'Paused: Google needs to be reconnected. What is already copied still works.';
  if (mail && !mail.backfill_done) return `Copying your mail in the background: ${s.total_documents} items so far.`;
  return `${s.total_documents} items copied to this PC, ${s.size_mb} MB.`;
}

export function sourceLine(name: string, src: IndexStatus['sources'][string]): string {
  const label = name === 'gmail' ? 'Mail' : name === 'drive' ? 'Drive' : 'Calendar';
  const state = src.error === 'reauth' ? 'needs Google reconnected' : src.error ? 'problem, retrying' : `updated ${agoText(src.last_run_s_ago)}`;
  return `${label}: ${src.documents} items, ${state}`;
}
