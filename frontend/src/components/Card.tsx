import type { ReactNode } from "react";

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-lg border border-line bg-surface ${className}`}>{children}</section>
  );
}

export function CardHeader({
  titre,
  description,
  actions,
}: {
  titre: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
      <div className="min-w-0">
        <h2 className="text-sm font-semibold text-ink">{titre}</h2>
        {description && <p className="mt-0.5 text-xs text-muted">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

export function CardBody({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`px-4 py-4 ${className}`}>{children}</div>;
}

/** Paire libellé / valeur, unité de base des vues en lecture seule. */
export function Donnee({
  libelle,
  children,
  indice,
}: {
  libelle: ReactNode;
  children: ReactNode;
  indice?: ReactNode;
}) {
  return (
    <div>
      <dt className="text-xs font-medium tracking-wide text-muted uppercase">{libelle}</dt>
      <dd className="mt-1 text-sm text-ink">{children}</dd>
      {indice && <p className="mt-0.5 text-xs text-muted">{indice}</p>}
    </div>
  );
}
