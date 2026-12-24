import type { OfferCard } from './types';
import { formatPrice, plural } from './utils';

type Price = Pick<OfferCard['price'], 'surchargeItems' | 'unknownSurcharges' | 'childAges'>;
type Unknown = Price['unknownSurcharges'][number];

/** Duži naziv bi razvukao karticu; ceo stoji u detaljima. */
const LONGEST_NAME = 40;

/** Zašto doplata nije u ceni. Iznos se ne poriče kad ga je agencija navela, a nama fali kurs. */
const REASON: Record<Unknown['reason'], string> = {
  NO_AMOUNT: 'iznos nije naveden',
  NO_CURRENCY: 'valuta nije navedena',
  NO_RATE: 'nije preračunata',
  NO_NIGHTS: 'broj noćenja nije naveden',
  AMBIGUOUS: 'iznos nije siguran',
};

/** Kratko, uz cenu u listi. Doplata sa nesigurnim iznosom jeste u ceni, pa nema znak plus. */
export function unknownSurchargesText(unknown: Unknown[]): string | null {
  const outside = unknown.filter((s) => s.reason !== 'AMBIGUOUS');
  const shown = outside.length > 0 ? outside : unknown;
  if (shown.length === 0) return null;
  const sign = outside.length > 0 ? '+ ' : '';
  if (shown.length === 1) return `${sign}${shortName(shown[0].name)}, ${amountOrReason(shown[0])}`;
  const reasons = new Set(shown.map((s) => REASON[s.reason]));
  const [reason] = reasons.size === 1 ? reasons : ['nisu u ceni'];
  const count = `${shown.length} ${plural(shown.length, 'doplata', 'doplate', 'doplata')}`;
  return `${sign}${count}, ${reason === REASON.NO_RATE ? 'nisu preračunate' : reason}`;
}

/** Puno, u razlaganju cene. */
export function unknownSurchargeText(surcharge: Unknown): string {
  const amount = agencyAmount(surcharge);
  return amount ? `${amount}, nije u zbiru jer nemamo kurs` : REASON[surcharge.reason];
}

const amountOrReason = (surcharge: Unknown) => agencyAmount(surcharge) ?? REASON[surcharge.reason];

const agencyAmount = ({ agencyAmount: amount, agencyCurrency: currency }: Unknown) =>
  amount !== null && currency !== null ? formatPrice(amount, currency) : null;

/** U sredini rečenice: "putno osiguranje". Skraćenica (AC, PDV) ostaje kakva je. */
function shortName(name: string): string {
  const inSentence = /^\p{Lu}\p{Ll}/u.test(name) ? name[0].toLowerCase() + name.slice(1) : name;
  return inSentence.length > LONGEST_NAME
    ? `${inSentence.slice(0, LONGEST_NAME - 1).trimEnd()}…`
    : inSentence;
}

/** Da li je u cenu ušla doplata po osobi i za decu; agencija za decu ne navodi ništa posebno. */
export const childrenPaySurcharge = ({ surchargeItems, childAges }: Price): boolean =>
  childAges.length > 0 &&
  surchargeItems.some(({ unit }) => unit === 'PER_PERSON' || unit === 'PER_PERSON_PER_NIGHT');
