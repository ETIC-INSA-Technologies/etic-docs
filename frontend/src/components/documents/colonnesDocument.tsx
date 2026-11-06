import type { Colonne } from "../../hooks/useColonnes";
import { tonStatut } from "../../lib/libelles";
import { libelleLivrableDesigne } from "../../lib/livrables";
import type { Document } from "../../types/api";
import { Badge } from "../Badge";

/** Colonnes communes aux listes de documents (explorateur, documents d'une étude). Sans clé
 *  de tri : une liste triable l'ajoute. */
export const COLONNE_TYPE: Colonne<Document> = {
  cle: "type",
  libelle: "Type",
  // Un document de livrable (PVFR, MET-20) dit aussi lequel : « L2 · Site », servi par le
  // serveur — ou « Livrable retiré » quand le livrable a quitté le JSON d'étude.
  rendu: (document) => (
    <>
      {document.type_code_affiche ?? document.type_code ?? `#${document.type_document_id}`}
      {document.livrable && (
        <span className="ml-1.5 text-xs text-muted">
          {libelleLivrableDesigne(document.livrable)}
        </span>
      )}
    </>
  ),
};

export const COLONNE_STATUT: Colonne<Document> = {
  cle: "statut",
  libelle: "Statut",
  rendu: (document) => <Badge ton={tonStatut(document.statut)}>{document.statut_libelle}</Badge>,
};

/** Le membre qui a importé ou généré le fichier, nommé par ETIC Members. Un tiret quand aucun
 *  auteur n'est connu, ou que l'annuaire n'a pas répondu. Jamais triable (`never`) : elle entre
 *  telle quelle dans une liste triable. */
export const COLONNE_AUTEUR: Colonne<Document, never> = {
  cle: "auteur",
  libelle: "Ajouté par",
  rendu: (document) => document.cree_par_nom ?? "—",
  classe: "whitespace-nowrap text-muted",
};
