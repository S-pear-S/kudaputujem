import { NextResponse, type NextRequest } from 'next/server';
import { API_BASE_URL } from '@/lib/config';
import { contentSecurityPolicy } from '@/lib/csp';

/** Svaki odgovor dobija svoj `nonce`. Next ga čita iz zaglavlja zahteva i upisuje u svoje skripte,
 * a to može samo na strani koja se pravi po zahtevu (`dynamic` u `app/layout.tsx`). */
export function middleware(request: NextRequest): NextResponse {
  const nonce = Buffer.from(crypto.randomUUID()).toString('base64');
  const policy = contentSecurityPolicy(
    nonce,
    API_BASE_URL,
    process.env.NODE_ENV === 'development',
  );
  const headers = new Headers(request.headers);
  headers.set('Content-Security-Policy', policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set('Content-Security-Policy', policy);
  return response;
}

export const config = {
  runtime: 'nodejs', // `API_BASE_URL` se čita pri pokretanju, ne pri build-u
  matcher: '/((?!_next/static|_next/image|favicon.ico).*)',
};
