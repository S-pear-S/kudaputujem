/** Šta strana sme da učita. Tekst na strani dolazi sa tuđih sajtova, pa je ovo druga brava iza
 * React-ovog ispisa: skripta bez `nonce` iz ovog odgovora se ne izvršava. */
export function contentSecurityPolicy(
  nonce: string,
  apiBaseUrl: string,
  isDevelopment: boolean,
): string {
  const directives: Record<string, string[]> = {
    'default-src': ["'self'"],
    // `strict-dynamic`: Next-ova skripta sa `nonce` sme da učita ostale. React u razvoju traži eval.
    'script-src': [
      "'self'",
      `'nonce-${nonce}'`,
      "'strict-dynamic'",
      ...(isDevelopment ? ["'unsafe-eval'"] : []),
    ],
    // Next i React pišu i `style` atribute, a oni ne mogu da nose `nonce`.
    'style-src': ["'self'", "'unsafe-inline'"],
    'img-src': ["'self'", 'data:'],
    'font-src': ["'self'"],
    // Predlozi mesta se traže iz pregledača.
    'connect-src': ["'self'", new URL(apiBaseUrl).origin, ...(isDevelopment ? ['ws:'] : [])],
    'object-src': ["'none'"],
    'base-uri': ["'none'"],
    'form-action': ["'self'"],
    'frame-ancestors': ["'none'"],
  };
  return Object.entries(directives)
    .map(([name, values]) => `${name} ${values.join(' ')}`)
    .join('; ');
}
