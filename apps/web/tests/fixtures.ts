import type {
  ComparedItem,
  ComparedOffer,
  OfferCard,
  OfferDeparture,
  OfferDetail,
  OtherOffer,
  RoomPrice,
  SearchResponse,
  TransportOption,
} from '@/lib/types';

/** Cena bez ijedne obavezne doplate. */
const withoutSurcharges = (total: string) => ({
  baseAmount: total,
  surchargeItems: [],
  unknownSurcharges: [],
  inAdvanceAmount: total,
  onSiteAmount: '0.00',
  notStatedAmount: '0.00',
});

/** Doplata koja nije u ceni, jer joj agencija ne navodi iznos. */
export const UNKNOWN_SURCHARGE = {
  name: 'Putno osiguranje',
  reason: 'NO_AMOUNT',
  agencyAmount: null,
  agencyCurrency: null,
} as const;

/** Izmišljena ponuda: smeštaj bez prevoza. Test menja samo ono što proverava. */
export function offer(changes: Partial<OfferCard> = {}): OfferCard {
  return {
    offerId: 1,
    title: 'Vila Proba, Hanioti',
    slug: 'vila-proba-hanioti',
    url: 'https://agencija.example/vila-proba',
    lastSeenAt: new Date().toISOString(),
    state: 'ACTIVE',
    agency: { name: 'Prva agencija', slug: 'prva' },
    accommodation: { name: 'Vila Proba', stars: null },
    destination: { id: 1, nameSr: 'Hanioti', slug: 'hanioti', countryCode: 'GR' },
    departure: {
      departureId: 10,
      startDate: '2099-07-01',
      endDate: '2099-07-11',
      nights: 10,
      transportType: 'OWN',
      boardType: 'RO',
      departurePlaceRaw: null,
    },
    matchingDepartures: 1,
    price: {
      totalAmount: '400.00',
      perPersonAmount: '200.00',
      currency: 'EUR',
      agencyTotalAmount: '400.00',
      agencyCurrency: 'EUR',
      adults: 2,
      childAges: [],
      ...withoutSurcharges('400.00'),
      rooms: [],
    },
    clicks: 0,
    transportIncluded: false,
    transportOptions: [],
    ...changes,
  };
}

export function bus(changes: Partial<TransportOption> = {}): TransportOption {
  return {
    offerId: 2,
    title: 'Autobus do Haniotija',
    url: 'https://prevoznik.example/hanioti',
    lastSeenAt: new Date().toISOString(),
    agency: { name: 'Druga agencija', slug: 'druga' },
    departure: {
      departureId: 20,
      startDate: '2099-06-30',
      endDate: '2099-07-12',
      nights: 12,
      transportType: 'BUS',
      boardType: 'NONE',
      departurePlaceRaw: 'Beograd',
    },
    price: {
      totalAmount: '120.00',
      perPersonAmount: '60.00',
      currency: 'EUR',
      agencyTotalAmount: '120.00',
      agencyCurrency: 'EUR',
      adults: 2,
      childAges: [],
      ...withoutSurcharges('120.00'),
    },
    ...changes,
  };
}

export const RATE = { eurRsd: '117.200000', source: 'FALLBACK', published: '2026-12-19' } as const;

export function results(changes: Partial<SearchResponse> = {}): SearchResponse {
  const data = changes.data ?? [offer()];
  return {
    exchangeRate: RATE,
    surchargesInPrices: false,
    data,
    total: data.length,
    page: 1,
    pageSize: 20,
    totalPages: 1,
    hasNext: false,
    unpricedOffers: 0,
    unavailableOffers: 0,
    agencyCount: 1,
    destination: null,
    accommodation: null,
    ...changes,
  };
}

export function roomPrice(changes: Partial<RoomPrice> = {}): RoomPrice {
  return {
    roomCode: '1/2',
    roomName: 'Studio',
    capacityAdults: 2,
    capacityExtra: 0,
    slot: 'ADULT',
    pricingBasis: 'PER_PERSON_PER_STAY',
    boardType: null,
    childAgeFrom: null,
    childAgeTo: null,
    amount: '200.00',
    currency: 'EUR',
    originalAmount: null,
    discountLabel: null,
    minStayNights: null,
    minPaying: null,
    notes: null,
    ...changes,
  };
}

export function departure(changes: Partial<OfferDeparture> = {}): OfferDeparture {
  return {
    ...offer().departure,
    transportType: 'BUS',
    departurePlaceRaw: 'Niš',
    state: 'ACTIVE',
    transportIncluded: true,
    estimate: offer().price,
    perNightAmount: '40.00',
    prices: [roomPrice()],
    surcharges: [],
    transportOptions: [],
    ...changes,
  };
}

/** Stavka odgovora `GET /api/compare`, za termin 10 ponude 1. */
export function compared(
  changes: Partial<ComparedOffer> = {},
  asked: Partial<ComparedItem> = {},
): ComparedItem {
  const { offerId, title, slug, url, lastSeenAt, agency, accommodation, destination } = offer();
  const compared: ComparedOffer = {
    offerId,
    title,
    slug,
    url,
    lastSeenAt,
    agency,
    accommodation,
    destination,
    state: 'ACTIVE',
    surcharges: [],
    departure: departure(),
    ...changes,
  };
  return {
    offerId: compared.offerId,
    departureId: compared.departure?.departureId ?? null,
    offer: compared,
    ...asked,
  };
}

/** Ista ponuda kod druge agencije: isti termin i uslovi kao `departure()`, 30 evra jeftinije. */
export function other(changes: Partial<OtherOffer> = {}): OtherOffer {
  return {
    offerId: 3,
    title: 'Vila Proba',
    slug: 'vila-proba',
    url: 'https://druga.example/vila-proba',
    lastSeenAt: new Date().toISOString(),
    agency: { name: 'Druga agencija', slug: 'druga' },
    departure: { ...offer().departure, departureId: 30, transportType: 'BUS' },
    transportIncluded: true,
    price: {
      totalAmount: '370.00',
      perPersonAmount: '185.00',
      currency: 'EUR',
      agencyTotalAmount: '370.00',
      agencyCurrency: 'EUR',
      adults: 2,
      childAges: [],
      ...withoutSurcharges('370.00'),
    },
    priceDifference: '-30.00',
    ...changes,
  };
}

export function detail(changes: Partial<OfferDetail> = {}): OfferDetail {
  const { offerId, title, slug, url, lastSeenAt, agency, accommodation, destination } = offer();
  return {
    exchangeRate: RATE,
    surchargesInPrices: false,
    offerId,
    title,
    slug,
    url,
    lastSeenAt,
    agency,
    accommodation,
    destination,
    state: 'ACTIVE',
    clicks: 0,
    description: null,
    highlights: [],
    included: [],
    notIncluded: [],
    departures: [departure()],
    surcharges: [],
    sameAccommodation: { departureId: 10, offers: [] },
    estimatesIncomplete: false,
    ...changes,
  };
}
