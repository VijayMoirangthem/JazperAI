import { canStart, handsSummary, isActive, runLine } from './handsStatus';
import type { HandsStatus } from '@/api/types';

const base = (o: Partial<HandsStatus> = {}): HandsStatus => ({
  available: true, unavailable_reason: '', enabled: true, phone_start: true, ready_to_start: true, screen_goes_to: 'groq',
  runs_today: 2, daily_cap: 20, run: null, pending: null, last: null, ...o,
});

describe('control my PC status text', () => {
  it('says why it cannot start, in the order a person can fix it', () => {
    expect(handsSummary(null)).toBe('');
    expect(handsSummary(base({ available: false, unavailable_reason: 'not Windows' }))).toBe('not Windows');
    expect(handsSummary(base({ enabled: false }))).toMatch(/^Off/);
    expect(handsSummary(base({ phone_start: false }))).toMatch(/phone is switched off/);
    expect(handsSummary(base({ ready_to_start: false }))).toMatch(/Not set up/);
    expect(handsSummary(base())).toMatch(/shown to groq only while/);
  });
  it('points at approvals while waiting', () => {
    expect(handsSummary(base({ pending: { task: 'x', state: 'awaiting_approval' } }))).toMatch(/Approvals/);
  });
  it('describes a run', () => {
    expect(runLine({ task: 'x', state: 'running', actions: 1 })).toBe('Working, 1 action…');
    expect(runLine({ task: 'x', state: 'running', awaiting: { line: 'press alt+f4', reason: 'closes' } })).toMatch(/Waiting for you: press alt\+f4/);
    expect(runLine({ task: 'x', state: 'done', summary: 'wrote it', actions: 3 })).toBe('Finished, 3 actions: wrote it');
    expect(runLine({ task: 'x', state: 'failed', error: 'no frames' })).toBe('Did not work: no frames');
  });
  it('only allows a start when ready, idle and given a task', () => {
    expect(canStart(base(), 'open notepad')).toBe(true);
    expect(canStart(base(), '  ')).toBe(false);
    expect(canStart(base({ ready_to_start: false }), 'x')).toBe(false);
    expect(canStart(base({ run: { task: 'x', state: 'running' } }), 'x')).toBe(false);
    expect(isActive(base({ run: { task: 'x', state: 'done' } }))).toBe(false);
  });
});
