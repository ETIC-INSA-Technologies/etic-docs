import type { SensTri } from "../types/api";
import { Th } from "./Table";

export interface EtatTri<K extends string = string> {
  tri: K;
  sens: SensTri;
}

/**
 * En-tête de colonne cliquable : trie sur `cle` et affiche la flèche du sens actif.
 * `aria-sort` porte l'état pour les lecteurs d'écran ; la flèche, elle, est décorative.
 */
export function EnTeteTriable<K extends string>({
  libelle,
  cle,
  etat,
  onTrier,
  className = "",
}: {
  libelle: string;
  cle: K;
  etat: EtatTri<K>;
  onTrier: (cle: K) => void;
  /** Classe supplémentaire sur le `<th>` (alignement, largeur). */
  className?: string;
}) {
  const actif = etat.tri === cle;
  const fleche = actif ? (etat.sens === "asc" ? "▲" : "▼") : "";
  return (
    <Th
      className={className}
      aria-sort={actif ? (etat.sens === "asc" ? "ascending" : "descending") : "none"}
    >
      <button
        type="button"
        onClick={() => onTrier(cle)}
        className={`inline-flex items-center gap-1 rounded-sm text-xs font-semibold tracking-wide uppercase select-none hover:text-ink ${
          actif ? "text-ink" : "text-muted"
        }`}
      >
        {libelle}
        <span aria-hidden="true" className="w-3 text-[0.65rem] leading-none">
          {fleche}
        </span>
      </button>
    </Th>
  );
}
