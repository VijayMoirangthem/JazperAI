import { agoText, indexSummary, sourceLine } from './indexStatus';
import type { IndexStatus } from '@/api/types';

const base = (o: Partial<IndexStatus> = {}): IndexStatus => ({
  enabled: true, total_documents: 120, chunks: 300, size_mb: 4.2, retention_days: 365, backfill_days: 90, encryption: 'none',
  sources: { gmail: { last_run_s_ago: 60, error: null, documents: 100, backfill_done: true }, drive: { last_run_s_ago: 3600, error: null, documents: 20 }, calendar: { last_run_s_ago: null, error: null, documents: 0 } }, ...o,
});

describe('index status text', () => {
  it('formats ages', () => {
    expect(agoText(null)).toBe('never');
    expect(agoText(30)).toBe('just now');
    expect(agoText(600)).toBe('10 min ago');
    expect(agoText(7200)).toBe('2 h ago');
    expect(agoText(4 * 86400)).toBe('4 days ago');
  });
  it('summarises each state', () => {
    expect(indexSummary(null)).toBe('');
    expect(indexSummary(base({ enabled: false }))).toMatch(/^Off/);
    expect(indexSummary(base({ total_documents: 0 }))).toMatch(/first copy/);
    expect(indexSummary(base())).toBe('120 items copied to this PC, 4.2 MB.');
    const reauth = base();
    reauth.sources.gmail.error = 'reauth';
    expect(indexSummary(reauth)).toMatch(/reconnected/);
    const filling = base();
    filling.sources.gmail.backfill_done = false;
    expect(indexSummary(filling)).toMatch(/Copying your mail/);
  });
  it('describes each source', () => {
    const s = base();
    expect(sourceLine('gmail', s.sources.gmail)).toBe('Mail: 100 items, updated just now');
    expect(sourceLine('drive', s.sources.drive)).toBe('Drive: 20 items, updated 60 min ago');
    expect(sourceLine('calendar', { ...s.sources.calendar, error: 'x' })).toBe('Calendar: 0 items, problem, retrying');
  });
});
