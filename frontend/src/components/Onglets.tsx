import { useId, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";

/** Classes d'un onglet, actif ou non — partagées avec les onglets-liens des paramètres. */
export function classeOnglet(actif: boolean): string {
  return `-mb-px border-b-2 px-0.5 pt-2 pb-2.5 text-sm ${
    actif ? "border-accent font-medium text-ink" : "border-transparent text-muted hover:text-ink"
  }`;
}

export interface Onglet {
  libelle: string;
  /** Une fonction reçoit `actif` : un panneau masqué peut ainsi différer ses lectures. */
  contenu: ReactNode | ((actif: boolean) => ReactNode);
  /** Le panneau s'étire sur la hauteur restante — dans un parent en colonne flex. */
  remplit?: boolean;
}

/**
 * Onglets (motif ARIA « tabs ») : un seul onglet dans l'ordre de tabulation,
 * flèches gauche/droite et Début/Fin pour passer de l'un à l'autre.
 *
 * Tous les panneaux restent MONTÉS, les inactifs sont seulement masqués : une
 * saisie en cours dans un panneau survit au passage sur un autre onglet.
 */
export function Onglets({ onglets, libelle }: { onglets: Onglet[]; libelle: string }) {
  const idBase = useId();
  const [actif, setActif] = useState(0);
  const idOnglet = (index: number) => `${idBase}-onglet-${index}`;
  const idPanneau = (index: number) => `${idBase}-panneau-${index}`;

  function clavier(evenement: KeyboardEvent<HTMLButtonElement>, index: number) {
    const cibles: Record<string, number> = {
      ArrowRight: index + 1,
      ArrowLeft: index - 1,
      Home: 0,
      End: onglets.length - 1,
    };
    if (!(evenement.key in cibles)) return;
    evenement.preventDefault();
    const cible = (cibles[evenement.key] + onglets.length) % onglets.length;
    setActif(cible);
    document.getElementById(idOnglet(cible))?.focus();
  }

  return (
    <>
      <div role="tablist" aria-label={libelle} className="mb-4 flex gap-6 border-b border-line">
        {onglets.map((onglet, index) => (
          <button
            key={index}
            type="button"
            role="tab"
            id={idOnglet(index)}
            aria-controls={idPanneau(index)}
            aria-selected={index === actif}
            tabIndex={index === actif ? 0 : -1}
            onClick={() => setActif(index)}
            onKeyDown={(evenement) => clavier(evenement, index)}
            className={classeOnglet(index === actif)}
          >
            {onglet.libelle}
          </button>
        ))}
      </div>
      {onglets.map((onglet, index) => (
        <div
          key={index}
          role="tabpanel"
          id={idPanneau(index)}
          aria-labelledby={idOnglet(index)}
          hidden={index !== actif}
          // Actif seulement : un `display` en classe ne doit pas disputer le sien à `hidden`.
          className={onglet.remplit && index === actif ? "flex flex-1 flex-col" : undefined}
        >
          {typeof onglet.contenu === "function"
            ? onglet.contenu(index === actif)
            : onglet.contenu}
        </div>
      ))}
    </>
  );
}
