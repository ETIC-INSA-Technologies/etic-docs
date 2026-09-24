import type { ReactNode } from "react";
import { TAILLES_PAGE } from "../hooks/useParametresListe";

/**
 * Bandeau au-dessus d'un tableau paginé, sur le modèle d'ETIC Members : les filtres, puis
 * combien d'éléments correspondent et quelle tranche est à l'écran ; à droite, la taille de
 * page puis les outils propres à la liste (sélecteur de colonnes). Quand les filtres
 * occupent toute la largeur, décompte et outils descendent ensemble sur une même ligne.
 *
 * Il se rend TOUJOURS, y compris pendant le chargement et sur un résultat vide : c'est par
 * lui qu'on retire le filtre qui a vidé la liste. Seul le décompte attend la réponse.
 */
export function OutilsListe({
  total,
  offset = 0,
  nombre,
  limit = TAILLES_PAGE[0],
  onChangerLimit,
  filtres,
  children,
  sansPagination = false,
}: {
  /** Nombre total d'éléments correspondant aux filtres ; absent avant la première réponse. */
  total?: number;
  /** Index du premier élément de la page. */
  offset?: number;
  /** Nombre d'éléments réellement affichés sur la page. */
  nombre: number;
  limit?: number;
  onChangerLimit?: (limit: number) => void;
  /** Filtres et recherche, rendus à gauche du décompte. */
  filtres?: ReactNode;
  /** Outils à droite, après la taille de page. */
  children?: ReactNode;
  /** Liste chargée d'un bloc (référentiel) : ni tranche affichée, ni taille de page. */
  sansPagination?: boolean;
}) {
  const premier = nombre === 0 ? 0 : offset + 1;
  const dernier = offset + nombre;

  return (
    <div className="mb-3 flex flex-wrap items-center gap-3 text-sm">
      {filtres && <div className="flex min-w-0 flex-wrap items-center gap-2">{filtres}</div>}
      {/* Décompte et outils forment UN bloc : si les filtres laissent assez de place, il se
          range sur leur ligne (décompte juste après, outils calés à droite) ; sinon il passe
          en entier à la ligne suivante, sans jamais séparer le décompte de la taille de page.
          `flex-auto` (base = largeur naturelle) décide de ce passage à la ligne, puis étire
          le bloc sur la place restante. */}
      <div className="flex flex-auto flex-wrap items-center justify-between gap-3">
        {total !== undefined ? (
          <span className="whitespace-nowrap text-muted">
            <strong className="font-semibold text-ink">{total.toLocaleString("fr-FR")}</strong>{" "}
            élément{total > 1 ? "s" : ""}
            {!sansPagination && nombre > 0 && total > nombre && (
              <>
                {" "}
                · {premier.toLocaleString("fr-FR")}–{dernier.toLocaleString("fr-FR")} affiché
                {dernier - premier > 0 ? "s" : ""}
              </>
            )}
          </span>
        ) : (
          <span />
        )}
        {/* `ml-auto` : sur un écran étroit où le bloc se replie, les outils restent à droite. */}
        <div className="ml-auto flex items-center gap-3">
          {!sansPagination && (
            <label className="inline-flex items-center gap-1.5 whitespace-nowrap text-muted select-none">
              Par page
              <select
                name="taille-page"
                value={limit}
                onChange={(evenement) => onChangerLimit?.(Number(evenement.target.value))}
                className="h-9 rounded-md border border-line bg-surface px-2 text-sm text-ink"
              >
                {TAILLES_PAGE.map((taille) => (
                  <option key={taille} value={taille}>
                    {taille}
                  </option>
                ))}
              </select>
            </label>
          )}
          {children}
        </div>
      </div>
    </div>
  );
}
