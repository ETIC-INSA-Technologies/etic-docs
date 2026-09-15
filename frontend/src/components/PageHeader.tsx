import type { ReactNode } from "react";

/**
 * En-tête d'écran : titre, description, actions.
 *
 * ⚠️ Rien ici ne cite le cahier des charges. La traçabilité vers les exigences
 * vit dans les commentaires et les noms de tests, jamais dans une chaîne rendue :
 * un membre d'ETIC n'a pas accès au cahier et ne sait pas ce qu'est un « ADM-01 ».
 */
export function PageHeader({
  titre,
  badge,
  description,
  actions,
}: {
  titre: string;
  /** Qualificatif accolé au titre (type d'objet, statut). */
  badge?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold text-ink">{titre}</h1>
          {badge}
        </div>
        {description && <p className="mt-1 max-w-prose text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
    </header>
  );
}
