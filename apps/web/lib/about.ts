// Stranica "O sajtu" i adresa iz User-Agent-a našeg programa (ADR 0006 tačka 36). Ime programa i
// putanja moraju da budu isti kao u `build_user_agent` skrepera
// (apps/scrapers/tests/test_user_agent_web.py).

/** Ime kojim se naš program predstavlja sajtovima agencija. */
export const BOT_NAME = 'KudaPutujemBot';
/** Putanja iz User-Agent-a; trajno vodi na deo stranice za agencije. */
export const BOT_PATH = '/bot';
export const ABOUT_PATH = '/o-sajtu';
export const AGENCIES_ID = 'agencije';

const EMAIL = /^[^\s@<>()"',;:]+@[^\s@<>()"',;:]+\.[a-z]{2,}$/i;

/** Kontakt adresa iz podešavanja `CONTACT_EMAIL`, bez podrazumevane vrednosti. `null` dok nije
 * zadata ili kad ne liči na adresu: tada se umesto nje piše da još nije objavljena, a stranica
 * ne ide u pretraživač. Čita se pri svakom pozivu, jer se zadaje pri pokretanju, ne pri build-u. */
export function contactEmail(): string | null {
  const value = process.env.CONTACT_EMAIL?.trim() ?? '';
  return EMAIL.test(value) ? value : null;
}
