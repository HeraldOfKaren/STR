import { dateLabel, deadlineInstant, duration, intervalLabel, localDay } from './format';

describe('Ready Room date and effort formatting', () => {
  it('uses the preference timezone across midnight and preserves date-only attention dates', () => {
    const timezone = 'America/Denver';
    expect(localDay('2026-12-08T01:00:00Z', timezone)).toBe('2026-12-07');
    expect(dateLabel('2026-12-08')).toBe('Tue, Dec 8');
    expect(intervalLabel('2026-12-08T06:30:00Z', '2026-12-08T07:30:00Z', timezone)).toMatch(
      /Dec 7.*Dec 8/,
    );
    expect(duration(0)).toBe('0 min');
    expect(duration(120)).toBe('2 hr');
    expect(duration(192)).toBe('3 hr 12 min');
  });

  it('converts summer and winter local deadlines and rejects skipped or repeated times', () => {
    const zone = 'America/Denver';
    expect(deadlineInstant('2026-07-15T09:00', zone)).toBe('2026-07-15T15:00:00.000Z');
    expect(deadlineInstant('2026-12-15T09:00', zone)).toBe('2026-12-15T16:00:00.000Z');
    expect(() => deadlineInstant('2026-03-08T02:30', zone)).toThrow('skipped or repeated');
    expect(() => deadlineInstant('2026-11-01T01:30', zone)).toThrow('skipped or repeated');
  });
});
