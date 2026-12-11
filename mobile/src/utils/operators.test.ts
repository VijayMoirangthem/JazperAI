import type { OperatorItem } from '@/api/types';
import { canPause, canResume, operatorStatus } from './operators';

const base: OperatorItem = { id: 'a', name: 'A', enabled: true, schedule: 'every 30 min', bot: 'jasper', deliver: 'none', paused: false, paused_reason: null, failures: 0, last_run: null };
const NOW = 1_000_000_000_000;

describe('operator rows', () => {
  it('describes each state', () => {
    expect(operatorStatus({ ...base, error: 'bad key' })).toBe('Rejected: bad key');
    expect(operatorStatus({ ...base, paused: true, paused_reason: '3 failures in a row' })).toBe('Paused: 3 failures in a row');
    expect(operatorStatus({ ...base, paused: true })).toBe('Paused');
    expect(operatorStatus({ ...base, enabled: false })).toMatch(/^Off/);
    expect(operatorStatus(base)).toBe('Not run yet');
    expect(operatorStatus({ ...base, last_run: { started: NOW / 1000 - 600, ms: 5, ok: 1, error: '', output: '' } }, NOW)).toBe('Last run 10 min ago: ok');
    expect(operatorStatus({ ...base, last_run: { started: NOW / 1000 - 7200, ms: 5, ok: 0, error: 'timed out', output: '' } }, NOW)).toBe('Last run 2 h ago failed: timed out');
  });
  it('offers pause or resume only where it makes sense', () => {
    expect(canPause(base)).toBe(true);
    expect(canPause({ ...base, paused: true })).toBe(false);
    expect(canPause({ ...base, enabled: false })).toBe(false);
    expect(canResume({ ...base, paused: true })).toBe(true);
    expect(canResume(base)).toBe(false);
    expect(canPause({ ...base, error: 'x' }) || canResume({ ...base, error: 'x', paused: true })).toBe(false);
  });
});
