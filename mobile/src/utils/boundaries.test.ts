import { boundarySummary, sortFlows, statusLabel, toneOf } from './boundaries';
import type { BoundaryFlow, BoundaryReport } from '@/api/types';

const flow = (o: Partial<BoundaryFlow>): BoundaryFlow => ({
  id: 'x', name: 'X', destination: 'd', data: 'data', when: 'w', status: 'active', risk: 'info', how_to_disable: 'h', detail: '', ...o,
});

describe('boundaries', () => {
  it('summarises in one plain sentence', () => {
    const r = (n: number, w: number): BoundaryReport => ({ schema: 1, summary: { flows: 9, sending_now: n, warnings: w }, flows: [] });
    expect(boundarySummary(null)).toBe('');
    expect(boundarySummary(r(0, 0))).toMatch(/Nothing is leaving/);
    expect(boundarySummary(r(1, 0))).toBe('1 service receives some of your data.');
    expect(boundarySummary(r(3, 2))).toBe('3 services receive your data. 2 of them get the content of what you say or write.');
  });

  it('labels and tones follow status and risk', () => {
    expect(statusLabel(flow({ status: 'active' }))).toBe('Sending');
    expect(statusLabel(flow({ id: 'local:logs' }))).toBe('On this PC');
    expect(statusLabel(flow({ status: 'configured' }))).toBe('Ready, not sending');
    expect(statusLabel(flow({ status: 'off' }))).toBe('Off');
    expect(toneOf(flow({ risk: 'warn' }))).toBe('warn');
    expect(toneOf(flow({ risk: 'notice' }))).toBe('notice');
    expect(toneOf(flow({ risk: 'warn', status: 'off' }))).toBe('muted');
    expect(toneOf(flow({ id: 'local:state', risk: 'info' }))).toBe('ok');
  });

  it('sorts warnings first and is stable', () => {
    const a = flow({ id: 'a', risk: 'info', status: 'off' });
    const b = flow({ id: 'b', risk: 'warn' });
    const c = flow({ id: 'c', risk: 'notice' });
    const d = flow({ id: 'd', risk: 'warn' });
    expect(sortFlows([a, b, c, d]).map((f) => f.id)).toEqual(['b', 'd', 'c', 'a']);
  });
});
