/** Explorateur de documents (ADM-01), import (ADM-02) et statut (DATA-03). */
import type {
  Document,
  DocumentLivrableEcriture,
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

/** MET-20 — rattache un document de livrable à un autre livrable de son étude ; un livrable
 *  absent du JSON, ou un document d'une autre cible, revient en `422` sur `livrable_id`. */
export function rattacherLivrable(id: number, livrableId: string) {
  const corps: DocumentLivrableEcriture = { livrable_id: livrableId };
  return api.patch<Document>(`/api/v1/documents/${id}/livrable`, corps);
}

/**
 * ADM-02 — import multipart (`fichier`, `etude_id`, `type_document_id`, `statut`).
 *
 * Le `statut` est **obligatoire et sans défaut** au contrat (décision §15.3) : un envoi qui
 * ne le porte pas revient en `422`, avant tout dépôt sur le Drive. Le formulaire le refuse
 * donc lui aussi, plutôt que de laisser partir un import voué à l'échec.
 */
export function importerDocument(formulaire: FormData) {
  return api.post<Document>("/api/v1/documents", undefined, { bodyBrut: formulaire });
}
