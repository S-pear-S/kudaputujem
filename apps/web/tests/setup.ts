import { cleanup } from '@testing-library/react';
import { afterEach, beforeEach, vi } from 'vitest';

/** Zaglavlja zahteva posetioca; test ih menja preko `requestHeaders.set`. */
export const requestHeaders = new Headers();
vi.mock('next/headers', () => ({ headers: async () => requestHeaders }));
beforeEach(() => requestHeaders.delete('X-Forwarded-For'));

afterEach(cleanup);
