import type { NextConfig } from "next";
import { ABOUT_PATH, AGENCIES_ID, BOT_PATH } from "./lib/about";

// `Content-Security-Policy` je u `middleware.ts`, jer se menja po zahtevu.
const SECURITY_HEADERS = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  // Za pregledače koji ne znaju `frame-ancestors`.
  { key: "X-Frame-Options", value: "DENY" },
  // Adresa nosi pretragu i izbor; drugom sajtu ide samo domen.
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
  },
  // Bez `includeSubDomains` i `preload`: teško se vraćaju, a domen još nije kupljen.
  { key: "Strict-Transport-Security", value: "max-age=31536000" },
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: SECURITY_HEADERS }];
  },
  // Adresa iz User-Agent-a našeg programa vodi na deo stranice "O sajtu" za agencije (ZADATAK 129).
  async redirects() {
    return [{ source: BOT_PATH, destination: `${ABOUT_PATH}#${AGENCIES_ID}`, permanent: true }];
  },
};

export default nextConfig;
