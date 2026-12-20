// Adresa API-ja. Čita se samo na serveru; forma je dobija kao prop, pa nema NEXT_PUBLIC_
// varijante. Zato adresa mora da bude dostupna i iz pregledača.
export const API_BASE_URL = process.env.API_BASE_URL ?? 'http://localhost:8080';
