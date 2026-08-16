import type { ReactNode } from "react";

/** État vide EXPLICITE (NFR-06) : jamais un tableau blanc sans explication.
 *  Le message dit pourquoi c'est vide et, si possible, quoi faire ensuite. */
export function EmptyState({
  titre,
  description,
  action,
}: {
  titre: string;
  description?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-line bg-surface px-6 py-12 text-center">
      <p className="text-sm font-semibold text-ink">{titre}</p>
      {description && <p className="mt-1 max-w-prose text-sm text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
