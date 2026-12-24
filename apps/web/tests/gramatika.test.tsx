import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import PaxSelector from '@/components/PaxSelector';
import { partyText } from '@/lib/party';
import { relativeTime } from '@/lib/utils';

describe('broj uz imenicu (ZADATAK 154)', () => {
  it.each([
    [1, '1 odraslog', '1 odrasli'],
    [2, '2 odrasla', '2 odrasla'],
    [4, '4 odrasla', '4 odrasla'],
    [5, '5 odraslih', '5 odraslih'],
    [12, '12 odraslih', '12 odraslih'],
    [21, '21 odraslog', '21 odrasli'],
  ])('%i: "za %s", a u izboru putnika "%s"', (adults, after, chosen) => {
    expect(partyText(adults, 0)).toBe(after);
    render(<PaxSelector id="p" value={{ adults, children: 0, rooms: null }} onChange={() => {}} />);
    expect(screen.getByRole('button').textContent).toBe(chosen);
  });

  afterEach(() => vi.useRealTimers());
  it.each([
    [1, 'pre 1 dan'],
    [2, 'pre 2 dana'],
    [11, 'pre 11 dana'],
    [21, 'pre 21 dan'],
  ])('pre %i dana', (days, text) => {
    vi.useFakeTimers({ now: new Date('2026-12-24T12:00:00Z') });
    expect(relativeTime(new Date(Date.now() - days * 86_400_000).toISOString())).toBe(text);
  });
});
