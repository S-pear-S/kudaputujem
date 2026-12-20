import {
  createStackParser,
  createTransport,
  linkedErrorsIntegration,
  makeDsn,
  nodeStackLineParser,
  Scope,
  ServerRuntimeClient,
  type ErrorEvent,
} from '@sentry/core';
import { SITE_URL } from './config';

const HIDDEN = '[sklonjeno]';
const IPV4 = /(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?!\w)/g;
const MAYBE_IPV6 = /(?<![\w:.])[\da-f]*:[\da-f:.]+(?!\w)/gi;
const EMAIL = /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g;
const CREDENTIALS = /(?<=:\/\/)[^\s/@]+@/g;
const QUERY = /(?<=\S)\?[^\s'"<>]+/g;

export function scrub(text: string): string {
  return text
    .replace(CREDENTIALS, `${HIDDEN}@`)
    .replace(EMAIL, HIDDEN)
    .replace(QUERY, `?${HIDDEN}`)
    .replace(IPV4, HIDDEN)
    .replace(MAYBE_IPV6, hideIpv6);
}

/** Vreme "12:30:45" liči na adresu, ali nije. */
function hideIpv6(found: string): string {
  const address = found.replace(/[.:]$/, '');
  return URL.canParse(`http://[${address}]/`) ? HIDDEN + found.slice(address.length) : found;
}

/** Sastavlja događaj iznova od dozvoljenih polja. Zato zahtev, zaglavlja i kolačići ne mogu da
 * prođu ni kad ih nova verzija biblioteke doda. */
function clean(event: ErrorEvent): ErrorEvent {
  return {
    type: undefined,
    event_id: event.event_id,
    timestamp: event.timestamp,
    platform: 'node',
    level: event.level,
    environment: event.environment,
    transaction: event.transaction,
    exception: {
      values: event.exception?.values?.map(({ type, value, stacktrace }) => ({
        type,
        value: scrub(value ?? ''),
        stacktrace: {
          frames: stacktrace?.frames?.map((frame) => ({
            filename: frame.filename && scrub(frame.filename),
            function: frame.function,
            lineno: frame.lineno,
            colno: frame.colno,
            in_app: frame.in_app,
          })),
        },
      })),
    },
  };
}

function createClient(dsn: string): ServerRuntimeClient {
  // Biblioteka neispravan DSN samo ispiše i nastavi, pa se greške nikad ne bi slale.
  if (!makeDsn(dsn)) throw new Error('SENTRY_DSN nije ispravan');
  const client = new ServerRuntimeClient({
    dsn,
    environment: SITE_URL ? 'production' : 'development',
    platform: 'node',
    sendDefaultPii: false,
    sendClientReports: false,
    integrations: [linkedErrorsIntegration()],
    stackParser: createStackParser(nodeStackLineParser()),
    transport: (options) =>
      createTransport(options, async ({ body }) => {
        const response = await fetch(options.url, {
          method: 'POST',
          body: body as BodyInit,
          cache: 'no-store',
          signal: AbortSignal.timeout(5000),
        });
        await response.arrayBuffer();
        return {
          statusCode: response.status,
          headers: {
            'x-sentry-rate-limits': response.headers.get('X-Sentry-Rate-Limits'),
            'retry-after': response.headers.get('Retry-After'),
          },
        };
      }),
    beforeSend: clean,
  });
  client.init();
  return client;
}

let client: ServerRuntimeClient | undefined;

/** Uključuje slanje samo uz `SENTRY_DSN`; bez nje vraća `undefined` i ništa se ne šalje. */
export function errorClient(): ServerRuntimeClient | undefined {
  const dsn = process.env.SENTRY_DSN;
  if (!dsn) return undefined;
  return (client ??= createClient(dsn));
}

/** `place` kaže gde je greška nastala. Bez adrese sa upitom: ona nosi izbor posetioca. */
export function reportError(error: unknown, place: string): void {
  const scope = new Scope();
  scope.setTransactionName(place);
  errorClient()?.captureException(error, { originalException: error }, scope);
}
