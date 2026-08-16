import type { ReactNode } from "react";

/**
 * Annonce explicite d'un point NON LIVRÉ par le Lot 1 (ARCHITECTURE.md §1.1).
 *
 * Règle de l'écran : là où le backend est stubbé, l'interface existe et le dit.
 * Jamais un bouton qui échoue en silence, jamais une action qui prétend
 * fonctionner. `reference` cite l'exigence ou la section ouverte pour que la
 * reprise au Lot 2 soit triviale à localiser.
 */
export function StubNotice({
  reference,
  children,
  titre = "Non disponible au Lot 1",
}: {
  reference: string;
  children?: ReactNode;
  titre?: string;
}) {
  return (
    <div className="rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="text-sm font-semibold text-warn">{titre}</p>
      {children && <div className="mt-1 max-w-prose text-sm text-ink">{children}</div>}
      <p className="mt-2 font-mono text-xs text-muted">{reference}</p>
    </div>
  );
}
