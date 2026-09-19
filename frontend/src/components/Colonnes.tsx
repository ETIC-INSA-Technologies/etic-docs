import type { Colonne } from "../hooks/useColonnes";
import { EnTeteTriable, type EtatTri } from "./EnTeteTriable";
import { Td, Th } from "./Table";

/** En-têtes des colonnes facultatives actives : triable quand la colonne porte une clé
 *  de tri, simple libellé sinon. */
export function EnTetesColonnes<T, K extends string>({
  colonnes,
  etat,
  onTrier,
}: {
  colonnes: readonly Colonne<T, K>[];
  etat: EtatTri<K>;
  onTrier: (cle: K) => void;
}) {
  return colonnes.map((colonne) =>
    colonne.tri ? (
      <EnTeteTriable
        key={colonne.cle}
        libelle={colonne.libelle}
        cle={colonne.tri}
        etat={etat}
        onTrier={onTrier}
      />
    ) : (
      <Th key={colonne.cle}>{colonne.libelle}</Th>
    ),
  );
}

/** Cellules d'une ligne pour les colonnes facultatives actives, dans le même ordre que
 *  leurs en-têtes. */
export function CellulesColonnes<T>({
  colonnes,
  ligne,
}: {
  colonnes: readonly Colonne<T, string>[];
  ligne: T;
}) {
  return colonnes.map((colonne) => (
    <Td key={colonne.cle} className={colonne.classe}>
      {colonne.rendu(ligne)}
    </Td>
  ));
}
