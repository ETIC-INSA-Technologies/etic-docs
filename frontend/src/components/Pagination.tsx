import { Button } from "./Button";

/**
 * Fenêtre de pages compacte : toujours la première et la dernière, la page courante et ses
 * voisines, une ellipse là où des pages sont sautées. Page 6 sur 20 : 1 … 5 6 7 … 20.
 */
function fenetre(courante: number, nbPages: number): (number | "ellipse")[] {
  const pages = new Set<number>([1, nbPages, courante, courante - 1, courante + 1]);
  const triees = [...pages].filter((p) => p >= 1 && p <= nbPages).sort((a, b) => a - b);

  const sortie: (number | "ellipse")[] = [];
  let precedente = 0;
  for (const page of triees) {
    if (page - precedente > 1) sortie.push("ellipse");
    sortie.push(page);
    precedente = page;
  }
  return sortie;
}

/** Pagination offset/limit alignée sur l'enveloppe `Paginated[T]` du backend
 *  (`{ items, total, limit, offset }`, ARCHITECTURE.md §3.3). Rien n'est rendu
 *  quand tout tient sur une page. */
export function Pagination({
  total,
  limit,
  offset,
  onChangerOffset,
}: {
  total: number;
  limit: number;
  offset: number;
  onChangerOffset: (offset: number) => void;
}) {
  const nbPages = Math.max(1, Math.ceil(total / limit));
  if (nbPages <= 1) return null;

  const page = Math.floor(offset / limit) + 1;
  const aller = (cible: number) => {
    const bornee = Math.min(Math.max(1, cible), nbPages);
    onChangerOffset((bornee - 1) * limit);
  };

  return (
    <nav
      aria-label="Pagination"
      className="flex flex-wrap items-center justify-center gap-2 border-t border-line px-4 py-3"
    >
      <Button taille="sm" disabled={page === 1} onClick={() => aller(page - 1)}>
        ‹ Précédent
      </Button>
      <div className="flex items-center gap-1">
        {fenetre(page, nbPages).map((p, index) =>
          p === "ellipse" ? (
            <span key={`e${index}`} aria-hidden="true" className="px-1 text-muted select-none">
              …
            </span>
          ) : (
            <Button
              key={p}
              taille="sm"
              variante={p === page ? "primaire" : "discret"}
              aria-current={p === page ? "page" : undefined}
              className="min-w-8 px-2"
              onClick={() => aller(p)}
            >
              {p}
            </Button>
          ),
        )}
      </div>
      <Button taille="sm" disabled={page === nbPages} onClick={() => aller(page + 1)}>
        Suivant ›
      </Button>
    </nav>
  );
}
