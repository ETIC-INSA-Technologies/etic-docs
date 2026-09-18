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
 * Filtres COMBINABLES de l'explorateur (ADM-01), DÉRIVÉS du contrat.
 *
 * Le backend expose DEUX filtres d'étude, volontairement distincts :
 * `etude` est l'**identifiant technique** (entier ≥ 1), `etude_numero` le
 * **identifiant d'étude** (MET-13, cahier §5.1.1). L'interface expose le second — c'est celui
 * que les membres connaissent — et garde le premier pour les liens profonds.
 * `type` est un CODE de type (`CE`, `FA`…), pas un identifiant.
 */
export type FiltresDocuments = ParamsDocuments;

export function listerDocuments(filtres: FiltresDocuments, signal?: AbortSignal) {
  const qs = queryString({
    etude: filtres.etude,
    etude_numero: filtres.etude_numero,
    type: filtres.type,
    statut: filtres.statut,
    recherche: filtres.recherche,
    tri: filtres.tri,
    sens: filtres.sens,
    limit: filtres.limit,
    offset: filtres.offset,
  });
  return api.get<Paginated<Document>>(`/api/v1/documents${qs}`, { signal });
}

/** DATA-03 — transitions contrôlées par la machine à états du backend :
 *  une transition invalide revient en 409 `invalid_status_transition`. */
export function changerStatutDocument(id: number, statut: StatutDocument) {
  const corps: DocumentStatutEcriture = { statut };
  return api.patch<Document>(`/api/v1/documents/${id}/statut`, corps);
}

/** ADM-02 — le statut à l'import est fixé par un paramètre applicatif (§15.3). */
export function importerDocument(formulaire: FormData) {
  return api.post<Document>("/api/v1/documents", undefined, { bodyBrut: formulaire });
}

/**
 * Lien d'ouverture Drive (INT-04 : le contenu n'est jamais servi par l'API).
 *
 * Le contrat porte bien le champ : `DocumentOut.lien_drive`, calculé par
 * `services/documents.py::lien_drive` à partir de `drive_file_id`. Le front ne
 * fabrique donc AUCUNE URL Drive — un repli `https://drive.google.com/file/d/…`
 * codé ici dupliquerait une règle qui appartient au backend et survivrait en
 * silence à un changement de mode de partage. Le champ étant `str | None` au
 * contrat, l'absence de lien se rend comme telle (`null`), jamais par une URL
 * inventée qui mènerait à une page d'erreur Google.
 */
export function lienDrive(document: Document): string | null {
  return document.lien_drive ?? null;
}
