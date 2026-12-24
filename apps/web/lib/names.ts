// Imena za prikaz. U bazi ostaje ono što je agencija napisala, a po tome se smeštaji i spajaju.

/** Skraćenice koje imaju samoglasnik, pa se ne prepoznaju po obliku. */
const ABBREVIATIONS = new Set(['SPA', 'VIP']);
/** Reči bez samoglasnika koje ipak nisu skraćenice: "Sv. Đorđe", "St. George". */
const SHORT_WORDS = new Set(['ST', 'SV', 'MT']);
/** Usred imena se pišu malim: "Vila na moru", "House of Sun". */
const MINOR_WORDS = new Set(['I', 'U', 'NA', 'SA', 'ZA', 'OD', 'DO', 'KOD', 'OF', 'BY', 'THE', 'AND']);
/** Do 39; veći se u imenima ne javljaju, a "MI" i "DI" jesu reči. */
const ROMAN = /^X{0,3}(IX|IV|V?I{0,3})$/;
/** Slogotvorno R je samoglasnik: "Krf", "Vrt". */
const VOWEL = /[AEIOUYR]|[^\u0000-\u024f]/;
/** Dvoslov kao jedan znak ima poseban oblik za početak reči. */
const TITLE_DIGRAPH: Record<string, string> = { Ǆ: 'ǅ', Ǉ: 'ǈ', Ǌ: 'ǋ' };

/** Ime koje je ceo izvor pisao velikim slovima dobija obično pisanje; svako drugo ostaje kakvo je. */
export function displayName(name: string): string {
  if (/\p{Ll}|\p{Lt}/u.test(name)) return name;
  return name.replace(/\p{L}[\p{L}\p{M}]*/gu, (word, at: number) => {
    const before = name.slice(0, at);
    const after = name.slice(at + word.length);
    if (/\p{L}['’]$/u.test(before) && word.length === 1) return word.toLowerCase(); // Andrew's
    if (MINOR_WORDS.has(word) && /\s$/.test(before) && /^\s+[\p{L}\d]/u.test(after)) {
      return word.toLowerCase();
    }
    return isKept(word) ? word : capitalized(word);
  });
}

/** Naslov je "ime, mesto, prevoz", a samo ime dolazi iz izvora, pa se svaki deo gleda za sebe. */
export const displayTitle = (title: string): string => title.split(', ').map(displayName).join(', ');

export const offerName = (offer: { title: string; accommodation: { name: string } | null }) =>
  offer.accommodation ? displayName(offer.accommodation.name) : displayTitle(offer.title);

const isKept = (word: string) =>
  word.length === 1 ||
  ABBREVIATIONS.has(word) ||
  ROMAN.test(word) ||
  (word.length <= 4 && !VOWEL.test(word) && !SHORT_WORDS.has(word));

const capitalized = (word: string) =>
  (TITLE_DIGRAPH[word[0]] ?? word[0]) + word.slice(1).toLowerCase();
