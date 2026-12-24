import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import Home from '@/app/page';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import PretragaPage from '@/app/pretraga/page';
import { SiteFooter, SiteHeader } from '@/components/SiteChrome';
import { RATE, bus, compared, departure, detail, offer, other, results, roomPrice } from './fixtures';

// Kontrast teksta po WCAG AA (F4): bar 4,5:1, a za krupan tekst 3:1. axe ga u jsdom-u ne meri, pa
// se boje čitaju iz Tailwind klasa: boja teksta i podloga nasleđuju se od najbližeg pretka koji ih
// zadaje. Preliv se računa po svojoj svetlijoj boji. Isključena polja su po WCAG 1.4.3 izuzeta.

type Rgb = [number, number, number]; // linearno, 0 do 1

const THEME = readFileSync(
  resolve(import.meta.dirname, '../node_modules/tailwindcss/theme.css'),
  'utf-8',
);

function colorOf(name: string): Rgb | null {
  if (name === 'white') return [1, 1, 1];
  const m = new RegExp(`--color-${name}: oklch\\(([\\d.]+)% ([\\d.]+) ([\\d.]+)\\)`).exec(THEME);
  if (!m) return null;
  const [lightness, chroma, hue] = [Number(m[1]) / 100, Number(m[2]), (Number(m[3]) * Math.PI) / 180];
  const [a, b] = [chroma * Math.cos(hue), chroma * Math.sin(hue)];
  const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m2 = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * l - 3.3077115913 * m2 + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m2 - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m2 + 1.707614701 * s,
  ].map((v) => Math.min(1, Math.max(0, v))) as Rgb;
}

const luminance = ([r, g, b]: Rgb) => 0.2126 * r + 0.7152 * g + 0.0722 * b;

function contrast(one: Rgb, two: Rgb): number {
  const [light, dark] = [luminance(one), luminance(two)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}

const classesOf = (el: Element) => (el.getAttribute('class') ?? '').split(/\s+/);

function nearest(el: Element, prefix: RegExp): Rgb | null {
  for (let at: Element | null = el; at; at = at.parentElement) {
    for (const c of classesOf(at)) {
      const color = prefix.test(c) ? colorOf(c.replace(prefix, '')) : null;
      if (color) return color;
    }
  }
  return null;
}

const DARK = colorOf('slate-900') as Rgb; // `body` u globals.css
const background = (el: Element) => nearest(el, /^(bg|from)-/) ?? [1, 1, 1];

function isLarge(el: Element): boolean {
  const all: string[] = [];
  for (let at: Element | null = el; at; at = at.parentElement) all.push(...classesOf(at));
  const size = all.find((c) => /^text-(xs|sm|base|lg|\d?xl)$/.test(c)) ?? 'text-base';
  return /^text-[2-9]xl$/.test(size) || (size === 'text-xl' && all.includes('font-bold'));
}

function problems(): string[] {
  const found = new Set<string>();
  const check = (el: Element, color: Rgb, text: string, needed: number) => {
    const ratio = contrast(color, background(el));
    if (ratio < needed) found.add(`${ratio.toFixed(2)} "${text.trim()}"`);
  };
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const text = walker.currentNode.textContent ?? '';
    const el = walker.currentNode.parentElement;
    if (!el || !/[\p{L}\p{N}·+]/u.test(text) || el.closest('script, style')) continue;
    if (el.closest('label')?.querySelector(':disabled')) continue;
    check(el, nearest(el, /^text-/) ?? DARK, text, isLarge(el) ? 3 : 4.5);
  }
  for (const input of document.querySelectorAll('input[placeholder]')) {
    // Bez svoje boje placeholder je upola providna boja teksta, a to je ispod 4,5:1.
    const own = classesOf(input).find((c) => c.startsWith('placeholder:text-'));
    const color = own && colorOf(own.replace('placeholder:text-', ''));
    check(input, color || (colorOf('slate-400') as Rgb), `${input.getAttribute('placeholder')}`, 4.5);
  }
  return [...found];
}

const fetchMock = vi.fn();
const answer = (body: unknown) => fetchMock.mockImplementation(async () => Response.json(body));

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  window.history.replaceState(null, '', '/');
});

describe('kontrast', () => {
  it('početna strana, zaglavlje i podnožje', () => {
    render(
      <>
        <SiteHeader />
        <Home />
        <SiteFooter />
      </>,
    );
    expect(problems()).toEqual([]);
  });

  it('broj putnika na početnoj se vidi', async () => {
    render(<Home />);
    await userEvent.click(screen.getByRole('button', { name: /^Putnici/ }));
    expect(screen.getAllByRole('status').map((el) => el.textContent)).toEqual(['2', '0']);
    expect(problems()).toEqual([]);
  });

  it('predlozi mesta', async () => {
    answer({
      data: [
        { id: 1, nameSr: 'Hanioti', slug: 'hanioti', kind: 'RESORT', activeOffers: 3, similar: false },
      ],
      accommodations: [],
    });
    render(<Home />);
    await userEvent.type(screen.getByRole('combobox', { name: /Destinacija/ }), 'han');
    expect((await screen.findByRole('option', { name: /Hanioti/ })).textContent).toContain('3 ponude');
    await userEvent.keyboard('{ArrowDown}');
    expect(problems()).toEqual([]);
  });

  it('rezultati', async () => {
    const own = offer({ transportIncluded: false, transportOptions: [bus()] });
    const gone = offer({ offerId: 2, state: 'EXPIRED' });
    answer(results({ data: [own, gone], unavailableOffers: 1, totalPages: 3 }));
    render(await PretragaPage({ searchParams: Promise.resolve({ page: '2' }) }));
    expect(problems()).toEqual([]);
  });

  it('detalji', async () => {
    const departures = [departure({ prices: [roomPrice()] })];
    answer(detail({ departures, sameAccommodation: { departureId: 10, offers: [other()] } }));
    const params = Promise.resolve({ idSlug: '1-vila' });
    render(await PonudaPage({ params, searchParams: Promise.resolve({ departureId: '10' }) }));
    expect(problems()).toEqual([]);
  });

  it('poređenje', async () => {
    answer({ data: [compared()], exchangeRate: RATE });
    render(await PorediPage({ searchParams: Promise.resolve({ ids: '1-10' }) }));
    expect(problems()).toEqual([]);
  });
});

it('odnos boja se računa kao u WCAG', () => {
  expect(contrast([1, 1, 1], [0, 0, 0])).toBeCloseTo(21);
  // Isto što je izmereno u pregledaču 24.12.2026.
  expect(contrast(colorOf('slate-400') as Rgb, [1, 1, 1])).toBeCloseTo(2.63, 1);
  expect(contrast(colorOf('blue-100') as Rgb, colorOf('blue-600') as Rgb)).toBeCloseTo(4.3, 1);
});
