import type { Colonne } from "../../hooks/useColonnes";
import { tonStatut } from "../../lib/libelles";
import type { Document } from "../../types/api";
import { Badge } from "../Badge";

/** Colonnes communes aux listes de documents (explorateur, documents d'une étude). Sans clé
 *  de tri : une liste triable l'ajoute. */
export const COLONNE_TYPE: Colonne<Document> = {
  cle: "type",
  libelle: "Type",
  rendu: (document) => document.type_code ?? `#${document.type_document_id}`,
};

export const COLONNE_STATUT: Colonne<Document> = {
  cle: "statut",
  libelle: "Statut",
  rendu: (document) => <Badge ton={tonStatut(document.statut)}>{document.statut_libelle}</Badge>,
};
