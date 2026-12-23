// Imena za tipove iz `api-types.ts`, koji pravi `npm run types` iz OpenAPI šeme API-ja.
// Ovde se ništa ne prepisuje ručno: kad se API promeni, tipovi se ponovo generišu.
// Novac je string, jer bi broj u JavaScript-u postao float.

import type { components, operations } from './api-types';

type Schemas = components['schemas'];

export type TransportType = Schemas['TransportType'];
export type BoardType = Schemas['BoardType'];
export type DepartureState = Schemas['DepartureState'];
export type SortBy = Schemas['SortBy'];
export type OfferCard = Schemas['OfferCard'];
export type SearchResponse = Schemas['SearchResponse'];
export type Suggestion = Schemas['SuggestionOut'];
export type OfferDetail = Schemas['OfferDetail'];
export type OfferDeparture = Schemas['OfferDepartureOut'];
export type ComparedItem = Schemas['ComparedItemOut'];
export type ComparedOffer = Schemas['ComparedOfferOut'];
export type ComparedDeparture = Schemas['ComparedDepartureOut'];
export type OtherOffer = Schemas['OtherOfferOut'];
export type SameAccommodation = Schemas['SameAccommodationOut'];
export type RoomPrice = Schemas['RoomPriceOut'];
export type Surcharge = Schemas['SurchargeOut'];
export type TransportOption = Schemas['TransportOptionOut'];
export type TransportMode = Schemas['TransportMode'];
export type DisplayCurrency = Schemas['DisplayCurrency'];
export type ExchangeRate = Schemas['ExchangeRateOut'];
export type AccommodationSuggestion = Schemas['AccommodationSuggestion'];
export type DestinationSuggestion = Schemas['DestinationSuggestion'];
export type DestinationsResponse = Schemas['DestinationsResponse'];

type SearchQuery = NonNullable<operations['search_api_search_get']['parameters']['query']>;

/** Parametri pretrage kako stoje u adresi stranice: imena iz API-ja, vrednosti još nisu proverene. */
export type SearchParams = { [K in keyof SearchQuery]?: string };
export type Sitemap = Schemas['SitemapResponse'];
