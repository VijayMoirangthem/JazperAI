import { asSpokenMessage, formatTime, kindLabel, parseTime, stepTime, whenText } from './digest';

describe('digest helpers', () => {
  it('parses and formats times', () => {
    expect(parseTime('07:30')).toBe(450);
    expect(parseTime('7:05')).toBe(425);
    expect(parseTime('24:00')).toBeNull();
    expect(parseTime('nope')).toBeNull();
    expect(formatTime(450)).toBe('07:30');
    expect(formatTime(-30)).toBe('23:30');
    expect(formatTime(1500)).toBe('01:00');
  });
  it('steps times and wraps past midnight', () => {
    expect(stepTime('07:30', 30)).toBe('08:00');
    expect(stepTime('00:00', -30)).toBe('23:30');
    expect(stepTime('23:45', 30)).toBe('00:15');
    expect(stepTime('garbage', 30)).toBe('00:30');
  });
  it('labels kinds and ages', () => {
    expect(kindLabel('morning')).toBe('Morning briefing');
    expect(kindLabel('evening')).toBe('Evening wrap-up');
    const now = Date.parse('2026-12-01T10:00:00Z');
    expect(whenText('2026-12-01T09:59:30Z', now)).toBe('just now');
    expect(whenText('2026-12-01T09:30:00Z', now)).toBe('30 min ago');
    expect(whenText('2026-12-01T06:00:00Z', now)).toBe('4 h ago');
    expect(whenText('2026-11-28T10:00:00Z', now)).toBe('3 days ago');
    expect(whenText('bad', now)).toBe('');
  });
  it('builds a speakable message', () => {
    const m = asSpokenMessage({ id: 7, kind: 'morning', created_at: '2026-12-01T01:00:00Z', language: 'english', text: 'Good morning', read_at: null });
    expect(m.text).toBe('Good morning');
    expect(m.from_slug).toBe('jasper');
    expect(m.id).toBe(-7);
  });
});
