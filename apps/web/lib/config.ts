// Adresa API-ja. Čita se samo na serveru; forma je dobija kao prop, pa nema NEXT_PUBLIC_
// varijante. Zato adresa mora da bude dostupna i iz pregledača.
export const API_BASE_URL = process.env.API_BASE_URL ?? 'http://localhost:8080';

/** Javna adresa sajta, za kanonske linkove i mapu sajta. Bez nje (razvoj, pregled) sajt traži od
 * pretraživača da ga ne čitaju. */
export const SITE_URL = process.env.SITE_URL ? new URL(process.env.SITE_URL).origin : null;
