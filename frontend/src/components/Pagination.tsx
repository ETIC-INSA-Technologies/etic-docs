import { Button } from "./Button";

/** Pagination offset/limit alignée sur l'enveloppe `Paginated[T]` du backend
 *  (`{ items, total, limit, offset }`, ARCHITECTURE.md §3.3). */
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
  if (total <= limit) return null;

  const page = Math.floor(offset / limit) + 1;
  const pages = Math.max(1, Math.ceil(total / limit));
  const premier = total === 0 ? 0 : offset + 1;
  const dernier = Math.min(offset + limit, total);

  return (
    <nav
      aria-label="Pagination"
      className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3"
    >
      <p className="text-xs text-muted">
        {premier}–{dernier} sur {total} · page {page} / {pages}
      </p>
      <div className="flex gap-2">
        <Button
          taille="sm"
          disabled={offset <= 0}
          onClick={() => onChangerOffset(Math.max(0, offset - limit))}
        >
          Précédent
        </Button>
        <Button
          taille="sm"
          disabled={offset + limit >= total}
          onClick={() => onChangerOffset(offset + limit)}
        >
          Suivant
        </Button>
      </div>
    </nav>
  );
}
