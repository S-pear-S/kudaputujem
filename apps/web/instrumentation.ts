import type { Instrumentation } from 'next';
import { errorClient, reportError } from '@/lib/errorReporting';

/** Neispravan `SENTRY_DSN` se vidi odmah pri pokretanju, a ne tek uz prvu grešku. */
export function register(): void {
  errorClient();
}

/** Iz zahteva se ne uzima ništa: putanja i zaglavlja nose podatke o posetiocu. */
export const onRequestError: Instrumentation.onRequestError = (error, _request, context) => {
  reportError(error, context.routePath);
};
