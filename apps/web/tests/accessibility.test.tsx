import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ErrorPage from '@/app/error';
import GlobalError from '@/app/global-error';
import NotFound from '@/app/not-found';
import ResultControls from '@/components/ResultControls';
import SearchForm from '@/components/SearchForm';

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ data: [], accommodations: [] })));
});

const form = () => render(<SearchForm apiBaseUrl="http://api" />);

describe('forma', () => {
  it('svako polje ima natpis', () => {
    form();
    const named = (role: string, name: string) => expect(screen.getByRole(role, { name })).toBeTruthy();
    named('combobox', 'Destinacija ili smeštaj');
    named('combobox', 'Prevoz');
    named('button', 'Putnici 2 odraslih');
    expect(screen.getByLabelText('Od datuma polaska').getAttribute('type')).toBe('date');
    expect(screen.getByLabelText('Do datuma polaska').getAttribute('type')).toBe('date');
  });

  it('cela se popunjava tastaturom, redom kojim se vidi', async () => {
    form();
    const visited: string[] = [];
    for (let i = 0; i < 6; i++) {
      await userEvent.tab();
      const at = document.activeElement as HTMLInputElement;
      visited.push(at.labels?.[0]?.textContent ?? at.textContent ?? '');
    }
    expect(visited).toEqual([
      'Destinacija ili smeštaj',
      'Od datuma polaska',
      'Do datuma polaska',
      'Putnici',
      'Prevoz',
      'Traži',
    ]);
  });

  it('broj putnika se menja tastaturom, a Escape vraća fokus', async () => {
    form();
    const pax = () => screen.getByRole('button', { name: /^Putnici/ });
    pax().focus();
    await userEvent.keyboard('{Enter}');
    expect(pax().getAttribute('aria-expanded')).toBe('true');
    const less = screen.getByRole('button', { name: 'Manje odraslih' });
    less.focus();
    await userEvent.keyboard('{Enter}{Enter}{Enter}');
    // Prvi brojač su odrasli, drugi deca.
    expect(screen.getAllByRole('status')[0].textContent).toBe('1');
    expect(document.activeElement).toBe(less); // i na granici
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('button', { name: 'Manje odraslih' })).toBeNull();
    expect(document.activeElement).toBe(pax());
    expect(pax().textContent).toBe('1 odrasli');
  });

  it('izlazak Tab-om zatvara izbor putnika', async () => {
    form();
    await userEvent.click(screen.getByRole('button', { name: /^Putnici/ }));
    screen.getByRole('button', { name: 'Potvrdi' }).focus();
    await userEvent.tab();
    expect(screen.queryByRole('button', { name: 'Potvrdi' })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole('combobox', { name: 'Prevoz' }));
  });

  it('greška je vezana za polje i vraća fokus na njega', async () => {
    form();
    const place = screen.getByRole('combobox', { name: 'Destinacija ili smeštaj' });
    await userEvent.type(place, 'nepoznato');
    await userEvent.click(screen.getByRole('button', { name: 'Traži' }));
    expect(document.activeElement).toBe(place);
    expect(place.getAttribute('aria-invalid')).toBe('true');
    expect(place.getAttribute('aria-describedby')).toBe(screen.getByRole('alert').id);
  });
});

it('kartice se menjaju strelicama', async () => {
  render(<ResultControls params={{}} />);
  screen.getByRole('tab', { name: 'Sortiranje' }).focus();
  await userEvent.tab(); // Tab preskače drugu karticu
  expect(screen.getByRole('tab', { name: 'Filteri' })).not.toBe(document.activeElement);
  screen.getByRole('tab', { name: 'Sortiranje' }).focus();
  await userEvent.keyboard('{ArrowRight}');
  const filters = screen.getByRole('tab', { name: 'Filteri', selected: true });
  expect(document.activeElement).toBe(filters);
  await userEvent.tab();
  expect(document.activeElement).toBe(screen.getByLabelText('Ukupna cena od (EUR)'));
});

describe('strane za grešku', () => {
  it('404 je na srpskom i vodi na pretragu', () => {
    render(<NotFound />);
    expect(screen.getByRole('heading', { name: 'Ova strana ne postoji' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Pretraži ponude' }).getAttribute('href')).toBe('/pretraga');
  });

  it.each([
    ['error', ErrorPage],
    ['global-error', GlobalError],
  ])('%s ne pokazuje detalje greške', async (_, Page) => {
    vi.spyOn(console, 'error').mockImplementation(() => {}); // <html> unutar <div>
    const reset = vi.fn();
    const props = { reset, error: new Error('lozinka baze') };
    render(<Page {...props} />);
    expect(screen.getByRole('alert').textContent).toContain('Došlo je do greške');
    expect(document.documentElement.textContent).not.toContain('lozinka');
    expect(screen.getByRole('link', { name: 'Pretraži ponude' }).getAttribute('href')).toBe('/pretraga');
    await userEvent.click(screen.getByRole('button', { name: 'Pokušaj ponovo' }));
    expect(reset).toHaveBeenCalledOnce();
  });
});
