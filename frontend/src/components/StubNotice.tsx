import type { ReactNode } from "react";

/**
 * Annonce explicite d'un point non livré (ARCHITECTURE.md §1.1).
 *
 * Règle de l'écran : là où le backend est stubbé, l'interface existe et le dit.
 * Jamais un bouton qui échoue en silence, jamais une action qui prétend
 * fonctionner.
 *
 * ⚠️ Le texte affiché est rédigé en langage métier : il dit ce qui n'est pas
 * possible aujourd'hui, jamais QUELLE exigence ou QUELLE section du cahier des
 * charges reste ouverte. La référence de reprise vit dans un commentaire
 * `TODO(Lot 1|2, …)` à l'endroit concerné, pas à l'écran.
 */
export function StubNotice({
  children,
  titre = "Fonctionnalité à venir",
}: {
  children?: ReactNode;
  titre?: string;
}) {
  return (
    <div className="rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="text-sm font-semibold text-warn">{titre}</p>
      {children && <div className="mt-1 max-w-prose text-sm text-ink">{children}</div>}
    </div>
  );
}
