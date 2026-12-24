import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import Home from '@/app/page';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import OSajtuPage from '@/app/o-sajtu/page';
import PretragaPage from '@/app/pretraga/page';
import CurrencySelector from '@/components/CurrencySelector';
import { SiteFooter, SiteHeader } from '@/components/SiteChrome';
import { RATE, bus, compared, departure, detail, offer, other, results, roomPrice } from './fixtures';

/** Predlozi uz prazan rezultat (ADR 0006 tačka 35), svih vrsta. */
const SUGGESTIONS = {
  complete: true,
  suggestions: [
    { kind: 'DATES', offers: 5, dateFrom: '2097-07-08', dateTo: '2097-07-14' },
    {
      kind: 'AREA',
      offers: 12,
      destination: { id: 7, nameSr: 'Halkidiki', slug: 'halkidiki', countryCode: 'GR' },
    },
    { kind: 'TRANSPORT', offers: 3, transportMode: 'AGENCY', transportType: null },
    { kind: 'NO_FILTERS', offers: 8 },
  ],
};

// Telefon (F5): bez vodoravnog pomeranja na 320 px i dugmad od bar 24 x 24 px (WCAG 2.2, 2.5.8).
// jsdom ne računa raspored, pa se širina i visina procenjuju iz Tailwind klasa, isto kao u
// pregledaču: visina je zadata (`h-*`, `min-h-*`) ili je unutrašnji razmak plus visina reda.
// Dugme ili link koji izgleda kao tekst (bez razmaka, pozadine i okvira) po 2.5.8 sme biti niži
// ako oko njega ima mesta; to jsdom ne meri, pa za njih važi najmanje jedan red sitnog teksta,
// a povećanje je posao za izgled (M6).

const PHONE = 320;
const TARGET = 24;
const TEXT_TARGET = 16;
const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'error').mockImplementation(() => {});
  window.history.replaceState(null, '', '/');
});

const answer = (body: unknown) => fetchMock.mockImplementation(async () => Response.json(body));

/** Klase koje važe na telefonu: bez `sm:`, `md:` i ostalih širih ekrana. */
function phoneClasses(el: Element): string[] {
  const value = el.getAttribute('class') ?? '';
  return value.split(/\s+/).filter((c) => c && !/^(sm|md|lg|xl|2xl):/.test(c));
}

/** Tailwind razmera: 1 = 4 px; `[Npx]` doslovno. */
function size(token: string): number | null {
  const literal = /^\[(\d+(?:\.\d+)?)px\]$/.exec(token);
  if (literal) return Number(literal[1]);
  return /^\d+(\.\d+)?$/.test(token) ? Number(token) * 4 : null;
}

function fixedWidth(el: Element): number | null {
  for (const c of phoneClasses(el)) {
    const m = /^(?:min-)?w-(.+)$/.exec(c);
    const px = m && size(m[1]);
    if (px) return px;
  }
  return null;
}

const LINE: Record<string, number> = {
  'text-xs': 16,
  'text-sm': 20,
  'text-base': 24,
  'text-lg': 28,
  'text-xl': 28,
};

function padding(classes: string[], side: 'y' | 'x'): number {
  const sides = side === 'y' ? ['t', 'b'] : ['l', 'r'];
  let total = 0;
  for (const s of sides) {
    let value = 0;
    for (const c of classes) {
      const m = new RegExp(`^p(${side}|${s})?-(.+)$`).exec(c);
      const px = m && size(m[2]);
      if (px !== null && px !== undefined) value = px;
    }
    total += value;
  }
  return total;
}

/** Visina reda: od elementa ili najbližeg pretka sa `text-*`; podrazumevano 24 px. */
function lineHeight(el: Element): number {
  for (let at: Element | null = el; at; at = at.parentElement) {
    const found = phoneClasses(at).find((c) => c in LINE);
    if (found) return LINE[found];
  }
  return 24;
}

function iconSize(el: Element): number {
  const icon = el.querySelector('svg');
  return Number(icon?.getAttribute('height') ?? icon?.getAttribute('width') ?? 0);
}

function explicit(classes: string[], axis: 'h' | 'w'): number | null {
  for (const c of classes) {
    const m = new RegExp(`^(?:min-)?(?:${axis}|size)-(.+)$`).exec(c);
    const px = m && size(m[1]);
    if (px) return px;
  }
  return null;
}

const isField = (el: Element) => ['INPUT', 'SELECT'].includes(el.tagName);

/** Izgleda kao tekst: bez unutrašnjeg razmaka, pozadine i okvira. */
function looksLikeText(el: Element): boolean {
  const classes = phoneClasses(el);
  return (
    !isField(el) &&
    padding(classes, 'y') === 0 &&
    !classes.some((c) => /^(bg-(?!transparent)|border(-\d)?$|rounded)/.test(c))
  );
}

function targetHeight(el: Element): number {
  const classes = phoneClasses(el);
  const hasText = isField(el) || Boolean(el.textContent?.trim());
  const content = Math.max(hasText ? lineHeight(el) : 0, iconSize(el));
  return explicit(classes, 'h') ?? padding(classes, 'y') + content;
}

function targetWidth(el: Element): number {
  const classes = phoneClasses(el);
  const fixed = explicit(classes, 'w');
  if (fixed) return fixed;
  // Tekst je bar jedno slovo; dugme sa tekstom je šire od 24 px čim ima tri slova.
  const text = isField(el) ? 'polje' : (el.textContent?.trim() ?? '');
  const content = text.length >= 3 ? TARGET : Math.max(text.length * 8, iconSize(el));
  return padding(classes, 'x') + content;
}

/** Link u tekstu je izuzet po 2.5.8; dugmad i polja nisu. */
function targets(): Element[] {
  return [...document.body.querySelectorAll('button, input, select, a')].filter((el) => {
    if (el.tagName !== 'A') return (el as HTMLInputElement).type !== 'hidden';
    const parent = el.parentElement;
    const inline =
      parent !== null &&
      ['P', 'SPAN', 'LI', 'TD'].includes(parent.tagName) &&
      (parent.textContent?.trim() ?? '') !== (el.textContent?.trim() ?? '');
    return !inline;
  });
}

function describeEl(el: Element): string {
  const name = el.getAttribute('aria-label') ?? el.textContent?.trim().slice(0, 40) ?? '';
  return `<${el.tagName.toLowerCase()}> "${name}" (${el.getAttribute('class') ?? ''})`;
}

function phoneProblems(): string[] {
  const problems: string[] = [];
  for (const el of document.body.querySelectorAll('*')) {
    const width = fixedWidth(el);
    if (width !== null && width > PHONE) problems.push(`širina ${width}px: ${describeEl(el)}`);
    if (el.tagName === 'TABLE' && !el.closest('.overflow-x-auto')) {
      problems.push(`tabela bez vodoravnog pomeranja unutar sebe: ${describeEl(el)}`);
    }
  }
  for (const el of targets()) {
    const [h, w] = [targetHeight(el), targetWidth(el)];
    const least = looksLikeText(el) ? TEXT_TARGET : TARGET;
    if (h < least || w < least) problems.push(`dugme ${w}x${h}px: ${describeEl(el)}`);
  }
  return problems;
}

describe('na telefonu', () => {
  it('početna strana i otvoren izbor putnika', async () => {
    render(<Home />);
    await userEvent.click(screen.getByRole('button', { name: /^Putnici/ }));
    expect(phoneProblems()).toEqual([]);
  });

  it('rezultati sa filterima i prevozom druge agencije', async () => {
    const card = offer({ transportOptions: [bus()] });
    answer(results({ data: [card, offer({ offerId: 2, title: 'Druga vila' })], totalPages: 3 }));
    render(await PretragaPage({ searchParams: Promise.resolve({ page: '2' }) }));
    await userEvent.click(screen.getByRole('tab', { name: /Filteri/ }));
    expect(phoneProblems()).toEqual([]);
  });

  it('prazan rezultat sa predlozima', async () => {
    fetchMock.mockImplementation(async (url: string) =>
      Response.json(String(url).includes('/suggestions') ? SUGGESTIONS : results({ data: [] })),
    );
    const page = await PretragaPage({ searchParams: Promise.resolve({ destinationSlug: 'hanioti' }) });
    await act(async () => {
      render(page);
    });
    expect((await screen.findAllByRole('listitem')).length).toBeGreaterThan(0);
    expect(phoneProblems()).toEqual([]);
  });

  it('prazan rezultat dok se predlozi traže', async () => {
    fetchMock.mockImplementation((url: string) =>
      String(url).includes('/suggestions')
        ? new Promise(() => {})
        : Promise.resolve(Response.json(results({ data: [] }))),
    );
    const page = await PretragaPage({ searchParams: Promise.resolve({ destinationSlug: 'hanioti' }) });
    await act(async () => {
      render(page);
    });
    expect(screen.getByText('Tražimo slične ponude…')).toBeTruthy();
    expect(phoneProblems()).toEqual([]);
  });

  it('detalji ponude sa cenama, doplatama i istim smeštajem', async () => {
    const prices = [roomPrice(), roomPrice({ slot: 'CHILD', childAgeFrom: 2, childAgeTo: 11 })];
    const departures = [departure({ prices }), departure({ departureId: 11 })];
    answer(detail({ departures, sameAccommodation: { departureId: 10, offers: [other()] } }));
    render(
      await PonudaPage({
        params: Promise.resolve({ idSlug: '1-vila-proba-hanioti' }),
        searchParams: Promise.resolve({}),
      }),
    );
    expect(phoneProblems()).toEqual([]);
  });

  it('poređenje', async () => {
    window.history.replaceState(null, '', '/poredi?ids=1-10,2-20');
    answer({ data: [compared(), compared({ offerId: 2 })], exchangeRate: RATE });
    render(await PorediPage({ searchParams: Promise.resolve({ ids: '1-10,2-20' }) }));
    expect(phoneProblems()).toEqual([]);
  });

  it('o sajtu, sa zaglavljem, podnožjem i kontakt adresom', () => {
    vi.stubEnv('CONTACT_EMAIL', 'kontakt@primer.rs');
    render(
      <>
        <SiteHeader />
        <OSajtuPage />
        <SiteFooter />
      </>,
    );
    expect(phoneProblems()).toEqual([]);
    vi.unstubAllEnvs();
  });

  it('izbor valute u podnožju', () => {
    render(<CurrencySelector />);
    expect(phoneProblems()).toEqual([]);
  });
});

describe('procena veličine', () => {
  it('prepoznaje preširok element i malo dugme', () => {
    render(
      <div>
        <div className="w-96 sm:w-[600px]">široko</div>
        <button type="button" className="p-0.5" aria-label="Zatvori">
          <svg width={12} height={12} />
        </button>
        <button type="button" className="text-[10px] leading-3">
          x
        </button>
        <table />
      </div>,
    );
    expect(phoneProblems()).toEqual([
      'širina 384px: <div> "široko" (w-96 sm:w-[600px])',
      'tabela bez vodoravnog pomeranja unutar sebe: <table> "" ()',
      'dugme 16x16px: <button> "Zatvori" (p-0.5)',
      'dugme 8x24px: <button> "x" (text-[10px] leading-3)',
    ]);
  });

  it('širina samo za širi ekran i dovoljno dugme prolaze', () => {
    render(
      <div>
        <div className="w-full sm:w-96">usko</div>
        <button type="button" className="px-3 py-2 text-sm">
          Primeni
        </button>
      </div>,
    );
    expect(phoneProblems()).toEqual([]);
  });
});
