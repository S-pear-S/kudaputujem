import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import OfferCard from '@/components/OfferCard';
import { UNKNOWN_SURCHARGE, bus, offer } from './fixtures';

const OTHER_AGENCIES = 'Prevoz drugih agencija (kupuje se posebno)';
const NO_TRANSPORT = 'Prevoz nije u ponudi, putujete samostalno';

describe('link na sajt agencije', () => {
  it.each(['https://agencija.example/a?b=1', 'http://agencija.example/a'])('za %s vodi na našu rutu koja broji', (url) => {
    render(<OfferCard offer={offer({ url })} transportMode="AGENCY" />);
    const link = screen.getByRole('link', { name: 'Na sajt: Prva agencija' });
    expect(link.getAttribute('href')).toBe('http://localhost:8080/go/10');
    expect(link.getAttribute('target')).toBe('_blank');
    expect(link.getAttribute('rel')).toContain('noopener');
  });

  it.each([
    'javascript:alert(1)',
    ' javascript:alert(1)',
    'data:text/html,x',
    '//agencija.example/a',
    '/pretraga',
    '',
  ])('ne postoji za %j', (url) => {
    render(
      <OfferCard
        offer={offer({ url, transportOptions: [bus({ url })] })}
        transportMode="AGENCY"
      />,
    );
    expect(screen.queryByRole('link', { name: /Na sajt/ })).toBeNull();
    expect(screen.getByRole('heading', { name: 'Vila Proba' })).toBeTruthy();
  });
});

it('ime vodi na vrh naših detalja, za isti broj odraslih', () => {
  render(<OfferCard offer={offer()} transportMode="AGENCY" />);
  const link = screen.getByRole('link', { name: 'Vila Proba' });
  // Sidro bi pregledač odvelo na termin, pa bi strana počela od sredine ili dna.
  expect(link.getAttribute('href')).toBe('/ponuda/1-vila-proba-hanioti?adults=2&departureId=10');
  expect(link.getAttribute('target')).toBeNull();
  expect(screen.getByRole('link', { name: 'Na sajt: Prva agencija' })).toBeTruthy();
});

it.each([
  [0, null],
  [1, '1 klik u poslednjih 30 dana'],
  [3, '3 klika u poslednjih 30 dana'],
  [12, '12 klikova u poslednjih 30 dana'],
])('broj klikova %i', (clicks, text) => {
  render(<OfferCard offer={offer({ clicks })} transportMode="AGENCY" />);
  expect(screen.queryByText(/klik/)?.textContent ?? null).toBe(text);
});

describe('prevoz', () => {
  it('drugih agencija stoji uz smeštaj bez prevoza', () => {
    render(<OfferCard offer={offer({ transportOptions: [bus()] })} transportMode="AGENCY" />);

    expect(screen.getByText('Prevoz nije u ceni', { exact: false })).toBeTruthy();
    expect(screen.getByRole('heading', { name: OTHER_AGENCIES })).toBeTruthy();
    const row = screen.getByRole('listitem');
    expect(row.textContent).toContain('Druga agencija');
    expect(row.textContent).toContain('Beograd');
    expect(row.textContent).toContain('120');
    const link = within(row).getByRole('link', { name: 'Na sajt: Druga agencija, prevoz' });
    expect(link.getAttribute('href')).toBe('http://localhost:8080/go/20');
    expect(screen.queryByText(NO_TRANSPORT)).toBeNull();
  });

  it('bez cene piše "cena na upit"', () => {
    render(
      <OfferCard
        offer={offer({ transportOptions: [bus({ price: null })] })}
        transportMode="AGENCY"
      />,
    );
    expect(screen.getByRole('listitem').textContent).toContain('cena na upit');
  });

  it('kad ga niko ne nudi, piše da se putuje samostalno', () => {
    render(<OfferCard offer={offer()} transportMode="AGENCY" />);
    expect(screen.getByText(NO_TRANSPORT)).toBeTruthy();
    expect(screen.queryByText(OTHER_AGENCIES)).toBeNull();
  });

  it('u načinu "Samostalno" nema ni ponuda prevoza ni napomene', () => {
    render(<OfferCard offer={offer({ transportOptions: [bus()] })} transportMode="OWN" />);
    expect(screen.queryByText(OTHER_AGENCIES)).toBeNull();
    expect(screen.queryByText(NO_TRANSPORT)).toBeNull();
  });

  it('u ceni se vidi u redu, bez prevoza drugih agencija', () => {
    const departure = {
      ...offer().departure,
      transportType: 'BUS' as const,
      departurePlaceRaw: 'Niš',
    };
    render(
      <OfferCard offer={offer({ departure, transportIncluded: true })} transportMode="AGENCY" />,
    );
    expect(screen.getByText('Autobus, polazak: Niš', { exact: false })).toBeTruthy();
    expect(screen.queryByText('Prevoz nije u ceni', { exact: false })).toBeNull();
    expect(screen.queryByText(NO_TRANSPORT)).toBeNull();
  });
});

it('obavezne doplate se vide uz cenu', () => {
  const price = { ...offer().price, unknownSurcharges: [UNKNOWN_SURCHARGE] };
  render(<OfferCard offer={offer({ price })} transportMode="AGENCY" />);
  expect(screen.getByText('+ putno osiguranje, iznos nije naveden')).toBeTruthy();
});

describe('istekla i popunjena ponuda', () => {
  it.each([
    ['EXPIRED', 'Istekla', 'Poslednja cena pre isteka'],
    ['SOLD_OUT', 'Popunjena', 'Poslednja cena pre popunjavanja'],
  ] as const)('%s ima oznaku i poslednju cenu', (state, label, lastPrice) => {
    render(<OfferCard offer={offer({ state })} transportMode="AGENCY" />);
    expect(screen.getByText(label)).toBeTruthy();
    expect(screen.getByText(lastPrice).nextElementSibling?.textContent).toContain('400');
    expect(screen.queryByText(/konačnu cenu potvrđuje agencija/)).toBeNull();
    // Ne kombinuje se sa prevozom, pa ne piše ni da prevoza nema.
    expect(screen.queryByText(NO_TRANSPORT)).toBeNull();
  });

  it('aktivna nema oznaku', () => {
    render(<OfferCard offer={offer()} transportMode="AGENCY" />);
    expect(screen.queryByText(/Istekla|Popunjena|Poslednja cena/)).toBeNull();
    expect(screen.getByText(/konačnu cenu potvrđuje agencija/)).toBeTruthy();
  });
});

describe('procena sa decom', () => {
  it('kad je zadat samo broj dece kaže kao za koje dete je računato', () => {
    const base = offer();
    const price = {
      ...base.price,
      childAges: [11, 11],
      childPricing: 'PRICE_LIST' as const,
      assumedChildAge: 11,
    };
    render(<OfferCard offer={{ ...base, price }} transportMode="AGENCY" />);
    expect(screen.getByText(/Procena za 2 odraslih i 2 deteta/)).toBeTruthy();
    expect(screen.getByText('Cena za decu računata kao za dete od 11 godina')).toBeTruthy();
  });

  it('kaže da su u ceni i deca, i kad je dete po ceni za odraslog', () => {
    const base = offer();
    const price = { ...base.price, adults: 2, childAges: [5], childPricing: 'AS_ADULT' as const };
    render(<OfferCard offer={{ ...base, price }} transportMode="AGENCY" />);
    expect(screen.getByText(/Procena za 2 odraslih i 1 dete/)).toBeTruthy();
    expect(
      screen.getByText('Dete računato po ceni za odraslog; kod agencije može biti niža'),
    ).toBeTruthy();
  });

  it('cena za decu od agencije je bez napomene', () => {
    const base = offer();
    const price = { ...base.price, childAges: [3, 9], childPricing: 'PRICE_LIST' as const };
    render(<OfferCard offer={{ ...base, price }} transportMode="AGENCY" />);
    expect(screen.getByText(/Procena za 2 odraslih i 2 deteta/)).toBeTruthy();
    expect(screen.queryByText(/po ceni za odraslog/)).toBeNull();
    expect(screen.queryByText(/dan povratka/)).toBeNull();
  });

  it('kod agencije koja uzrast računa na dan povratka kaže zašto dete može biti starije', () => {
    const base = offer();
    const price = {
      ...base.price,
      childAges: [11],
      childPricing: 'AS_ADULT' as const,
      childAgeOn: 'RETURN' as const,
    };
    render(<OfferCard offer={{ ...base, price }} transportMode="AGENCY" />);
    expect(
      screen.getByText(
        'Agencija računa uzrast na dan povratka: dete koje tokom boravka puni godine računato je kao starije',
      ),
    ).toBeTruthy();
  });
});
