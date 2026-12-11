import { expiryText, offerText, usageText } from './rules';
import type { StandingRule } from '@/api/types';

const rule = (o: Partial<StandingRule> = {}): StandingRule => ({
  id: 1, action: 'email.send_external', address: 'kunal@example.com', description: 'Email kunal@example.com', expires_at: 0, daily_cap: 5,
  uses_total: 0, uses_today: 0, last_used: null, active: true, ...o,
});

describe('standing rule text', () => {
  it('describes the offer', () => {
    expect(offerText({ action: 'email.send_external', address: 'a@b.com', days: 30, daily_cap: 5 })).toBe('Email a@b.com without asking, for 30 days (at most 5 a day)');
    expect(offerText({ action: 'file.share', address: 'a@b.com', days: 30, daily_cap: 5 })).toMatch(/^Share files \(view only\) with a@b.com/);
  });
  it('describes expiry', () => {
    const now = Date.UTC(2026, 11, 1);
    expect(expiryText(now / 1000 + 5 * 86400, now)).toBe('expires in 5 days');
    expect(expiryText(now / 1000 + 3600, now)).toBe('expires tomorrow');
    expect(expiryText(now / 1000 - 10, now)).toBe('expires today');
  });
  it('describes use', () => {
    expect(usageText(rule())).toBe('Not used yet. 0 of 5 used today');
    expect(usageText(rule({ uses_total: 1, uses_today: 1 }))).toBe('Used 1 time. 1 of 5 used today');
    expect(usageText(rule({ uses_total: 7, uses_today: 2 }))).toBe('Used 7 times. 2 of 5 used today');
  });
});
