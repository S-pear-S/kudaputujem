import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ResultControls from '@/components/ResultControls';
import type { SearchParams } from '@/lib/types';

const push = vi.hoisted(() => vi.fn());
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }));

beforeEach(() => push.mockReset());

const FOUND: SearchParams = { destinationSlug: 'hanioti', dateFrom: '2099-07-01', adults: '3' };

function pushed(): Record<string, string> {
  expect(push).toHaveBeenCalledTimes(1);
  const [path, query] = (push.mock.calls[0][0] as string).split('?');
  expect(path).toBe('/pretraga');
  return Object.fromEntries(new URLSearchParams(query));
}

const field = (name: string) => screen.getByLabelText(name) as HTMLInputElement;
const apply = () => userEvent.click(screen.getByRole('button', { name: 'Primeni filtere' }));
async function openFilters(params: SearchParams) {
  const view = render(<ResultControls params={params} />);
  await userEvent.click(screen.getByRole('tab', { name: /Filteri/ }));
  return view;
}

describe('dok nova strana ne stigne (ZADATAK 154)', () => {
  const FILTERED = { ...FOUND, priceMax: '700' };
  const sort = () => userEvent.selectOptions(field('Sortiraj po'), 'DATE-DESC');
  const remove = () => userEvent.click(screen.getByRole('button', { name: 'Ukloni filtere' }));

  it.each([
    ['sortiranje', async () => void render(<ResultControls params={FILTERED} />), sort],
    ['filteri', async () => void (await openFilters(FILTERED)), apply],
    ['uklanjanje filtera', async () => void (await openFilters(FILTERED)), remove],
  ])('%s: piše da se učitava, a drugi klik ne šalje još jedan upit', async (_, open, act_) => {
    let arrive = () => {};
    push.mockReturnValueOnce(new Promise<void>((resolve) => (arrive = resolve)));
    await open();
    expect(document.querySelector('[aria-live]')?.textContent).toBe('');
    await act_();
    expect(document.querySelector('[aria-live]')?.textContent).toBe('Učitavam…');
    await act_();
    expect(push).toHaveBeenCalledTimes(1);

    await act(async () => arrive());
    expect(document.querySelector('[aria-live]')?.textContent).toBe('');
    await act_();
    expect(push).toHaveBeenCalledTimes(2);
  });
});

describe('sortiranje', () => {
  it('nudi sve što API prima', () => {
    render(<ResultControls params={{}} />);
    const values = screen.getAllByRole('option').map((o) => (o as HTMLOptionElement).value);
    expect(values).toEqual(
      ['PRICE', 'DATE', 'NIGHTS', 'UPDATED'].flatMap((by) => [`${by}-ASC`, `${by}-DESC`]),
    );
    expect(field('Sortiraj po').value).toBe('PRICE-ASC');
  });

  it('odmah menja adresu, čuva ostalo i vraća na prvu stranu', async () => {
    render(<ResultControls params={{ ...FOUND, priceMax: '700', page: '3' }} />);
    await userEvent.selectOptions(field('Sortiraj po'), 'DATE-DESC');
    expect(pushed()).toEqual({ ...FOUND, priceMax: '700', sortBy: 'DATE', sortDir: 'DESC' });
  });

  it('pokazuje izbor iz adrese, a neispravan zamenjuje podrazumevanim', () => {
    const { rerender } = render(<ResultControls params={{ sortBy: 'NIGHTS', sortDir: 'DESC' }} />);
    expect(field('Sortiraj po').value).toBe('NIGHTS-DESC');
    rerender(<ResultControls params={{ sortBy: 'DROP' }} />);
    expect(field('Sortiraj po').value).toBe('PRICE-ASC');
  });
});

describe('filteri', () => {
  it('svi idu u adresu, uz ostale parametre', async () => {
    await openFilters({ ...FOUND, sortBy: 'DATE', sortDir: 'ASC', page: '2' });
    await userEvent.type(field('Ukupna cena od (EUR)'), '100');
    await userEvent.type(field('Ukupna cena do (EUR)'), '700.50');
    await userEvent.type(field('Noćenja od'), '7');
    await userEvent.type(field('Noćenja do'), '10');
    await userEvent.selectOptions(field('Usluga'), 'Polupansion');
    await userEvent.selectOptions(field('Vrsta prevoza'), 'Autobus');
    await apply();
    expect(pushed()).toEqual({
      ...FOUND,
      sortBy: 'DATE',
      sortDir: 'ASC',
      priceMin: '100',
      priceMax: '700.50',
      nightsMin: '7',
      nightsMax: '10',
      boardType: 'HB',
      transportType: 'BUS',
      transportMode: 'AGENCY',
    });
  });

  it('polja nose vrednosti iz adrese, i kad se adresa promeni', async () => {
    const { rerender } = await openFilters({ priceMax: '700', boardType: 'AI' });
    expect(screen.getByRole('tab', { name: 'Filteri (2)' })).toBeTruthy();
    expect(field('Ukupna cena do (EUR)').value).toBe('700');
    expect(field('Usluga').value).toBe('AI');
    rerender(<ResultControls params={{ nightsMin: '7' }} />);
    expect(field('Ukupna cena do (EUR)').value).toBe('');
    expect(field('Noćenja od').value).toBe('7');
    expect(screen.getByRole('tab', { name: 'Filteri (1)' })).toBeTruthy();
  });

  it('filter cene važi za ceo sastav, pa deca i sobe ostaju u adresi (C7)', async () => {
    const party: SearchParams = { children: '2', rooms: '1' };
    await openFilters({ ...FOUND, ...party });
    await userEvent.type(field('Ukupna cena do (EUR)'), '900');
    await apply();
    const [, query] = (push.mock.calls[0][0] as string).split('?');
    const sent = new URLSearchParams(query);
    expect(sent.get('children')).toBe('2');
    expect(sent.get('rooms')).toBe('1');
    expect(sent.get('adults')).toBe('3');
    expect(sent.get('priceMax')).toBe('900');
  });

  it('ispražnjeno polje skida filter', async () => {
    await openFilters({ ...FOUND, priceMax: '700' });
    await userEvent.clear(field('Ukupna cena do (EUR)'));
    await apply();
    expect(pushed()).toEqual({ ...FOUND, transportMode: 'AGENCY' });
  });

  it('uklanjanje skida sve filtere i ništa drugo', async () => {
    await openFilters({ ...FOUND, sortBy: 'DATE', priceMin: '1', nightsMax: '9', boardType: 'RO' });
    await userEvent.click(screen.getByRole('button', { name: 'Ukloni filtere' }));
    expect(pushed()).toEqual({ ...FOUND, sortBy: 'DATE' });
  });

  it('samostalan prevoz nema vrstu prevoza', async () => {
    await openFilters({ ...FOUND, transportType: 'BUS' });
    await userEvent.selectOptions(field('Način prevoza'), 'Samostalno');
    expect(screen.queryByLabelText('Vrsta prevoza')).toBeNull();
    await apply();
    expect(pushed()).toEqual({ ...FOUND, transportMode: 'OWN' });
  });

  it.each([
    ['Ukupna cena od (EUR)', 'Ukupna cena do (EUR)', 'Najniža cena je veća od najviše.'],
    ['Noćenja od', 'Noćenja do', 'Najmanji broj noćenja je veći od najvećeg.'],
  ])('obrnut raspon se ne šalje: %s', async (low, high, message) => {
    await openFilters(FOUND);
    await userEvent.type(field(low), '20');
    await userEvent.type(field(high), '9');
    await apply();
    expect(screen.getByRole('alert').textContent).toBe(message);
    expect(push).not.toHaveBeenCalled();
  });

  it('nema filtera za zvezdice, jer ih adapteri ne čitaju', async () => {
    await openFilters({});
    expect(screen.queryByText(/zvezdic/i)).toBeNull();
  });
});

describe('izbor za poređenje', () => {
  // Server je ove parametre dobio pre nego što je izabrana druga ponuda.
  const stale = { ...FOUND, priceMax: '700', ids: '1-10' } as SearchParams;
  const choose = (ids: string) => window.history.replaceState(null, '', `/pretraga?ids=${ids}`);

  it('ostaje posle sortiranja', async () => {
    render(<ResultControls params={stale} />);
    choose('1-10,2-20');
    await userEvent.selectOptions(field('Sortiraj po'), 'DATE-DESC');
    expect(pushed().ids).toBe('1-10,2-20');
  });

  it('ostaje posle filtera', async () => {
    await openFilters(stale);
    choose('1-10,2-20');
    await apply();
    expect(pushed().ids).toBe('1-10,2-20');
  });

  it('ostaje i kad se filteri uklone, a poništen se ne vraća', async () => {
    await openFilters(stale);
    window.history.replaceState(null, '', '/pretraga');
    await userEvent.click(screen.getByRole('button', { name: 'Ukloni filtere' }));
    expect(pushed()).toEqual(FOUND);
  });
});
