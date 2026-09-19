/** Explorateur de documents (ADM-01), import (ADM-02) et statut (DATA-03). */
import type {
  Document,
  DocumentStatutEcriture,
  Paginated,
  ParamsDocuments,
  StatutDocument,
} from "../types/api";
import { api, queryString } from "./client";

/**
 * Filtres COMBINABLES de l'explorateur (ADM-01, `ParamsDocuments`), DÉRIVÉS du contrat.
 *
 * Le backend expose DEUX filtres d'étude, volontairement distincts :
 * `etude` est l'**identifiant technique** (entier ≥ 1), `etude_numero` le
 * **identifiant d'étude** (MET-13, cahier §5.1.1). L'interface expose le second — c'est celui
 * que les membres connaissent — et garde le premier pour les liens profonds.
 * `type` est un CODE de type (`CE`, `FA`…), pas un identifiant.
 */
export function listerDocuments(filtres: ParamsDocuments, signal?: AbortSignal) {
  return api.get<Paginated<Document>>(`/api/v1/documents${queryString(filtres)}`, { signal });
}

/** DATA-03 — transitions contrôlées par la machine à états du backend :
 *  une transition invalide revient en 409 `invalid_status_transition`. */
export function changerStatutDocument(id: number, statut: StatutDocument) {
  const corps: DocumentStatutEcriture = { statut };
  return api.patch<Document>(`/api/v1/documents/${id}/statut`, corps);
}

/** ADM-02 — statut encore fixé par un paramètre. TODO(Lot 2 — ADM-02, §8.2) : statut
 *  choisi obligatoirement à l'import, paramètre `documents.statut_import_defaut` retiré. */
export function importerDocument(formulaire: FormData) {
  return api.post<Document>("/api/v1/documents", undefined, { bodyBrut: formulaire });
}
