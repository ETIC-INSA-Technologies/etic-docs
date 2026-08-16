import type { ReactNode } from "react";

export function PageHeader({
  titre,
  description,
  reference,
  actions,
}: {
  titre: string;
  description?: ReactNode;
  /** Exigence couverte (`ADM-01`, `NFR-04`…) : rend la traçabilité au cahier
   *  des charges visible depuis l'écran lui-même. */
  reference?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <h1 className="text-xl font-semibold text-ink">{titre}</h1>
          {reference && (
            <span className="rounded border border-line px-1.5 py-0.5 font-mono text-[11px] text-muted">
              {reference}
            </span>
          )}
        </div>
        {description && <p className="mt-1 max-w-prose text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
    </header>
  );
}
