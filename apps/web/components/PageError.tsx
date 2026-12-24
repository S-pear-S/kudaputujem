/** Detalji greške ostaju u logu servera. Link je običan `<a>`, da se strana učita iznova. */
export default function PageError({ retry }: { retry: () => void }) {
  return (
    <div role="alert" className="max-w-4xl mx-auto px-4 py-8 text-sm text-slate-600">
      <h1 className="text-xl font-bold text-slate-900 mb-2">Došlo je do greške</h1>
      <p className="mb-4">Greška je kod nas. Pokušajte ponovo za nekoliko minuta.</p>
      <p className="flex gap-6">
        <button type="button" onClick={retry} className="inline-block py-1 text-blue-600 font-medium">
          Pokušaj ponovo
        </button>
        <a href="/pretraga" className="inline-block py-1 text-blue-600 font-medium">
          Pretraži ponude
        </a>
      </p>
    </div>
  );
}
