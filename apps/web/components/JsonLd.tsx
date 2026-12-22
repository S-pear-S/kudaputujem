/** `<` iz naslova agencije ne sme da zatvori `<script>`. Skripta tipa `application/ld+json` se ne
 * izvršava, pa joj ne treba `nonce`. */
export default function JsonLd({ data }: { data: Record<string, unknown> | null }) {
  if (!data) return null;
  return (
    <script
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: JSON.stringify(data).replace(/</g, '\\u003c') }}
    />
  );
}
