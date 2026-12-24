import { cleanup } from '@testing-library/react';
import { useSyncExternalStore } from 'react';
import { afterEach, beforeEach, vi } from 'vitest';

/** Zaglavlja zahteva posetioca; test ih menja preko `requestHeaders.set`. */
export const requestHeaders = new Headers();
vi.mock('next/headers', () => ({ headers: async () => requestHeaders }));
beforeEach(() => [...requestHeaders.keys()].forEach((name) => requestHeaders.delete(name)));

/** Kao u Next-u: `useSearchParams` prati adresu i kad je promeni `history.replaceState`. */
const listeners = new Set<() => void>();
const replaceState = window.history.replaceState.bind(window.history);
window.history.replaceState = (...args) => {
  replaceState(...args);
  listeners.forEach((notify) => notify());
};
function useSearchParams(): URLSearchParams {
  const search = useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    () => window.location.search,
    () => window.location.search,
  );
  return new URLSearchParams(search);
}
vi.mock('next/navigation', () => ({
  useSearchParams,
  usePathname: () => window.location.pathname,
  useRouter: () => ({ push: () => {} }),
  notFound: () => {
    throw new Error('NOT_FOUND');
  },
}));
beforeEach(() => replaceState(null, '', '/'));

afterEach(cleanup);
