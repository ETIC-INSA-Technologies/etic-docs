/** Référentiel des types de documents (ADM-03, §8.3). */
import type {
  AvenantsTypeEcriture,
  Balise,
  BalisesTemplate,
  BalisesTypeEcriture,
  DossierTemplates,
  ParamsTypesDocument,
  TemplateDrive,
  TypeContrat,
  TypeDocument,
  TypeDocumentCreation,
  TypeDocumentMaj,
} from "../types/api";
import { chaineRequete } from "@etic-insa/auth";
import { api } from "./client";

/**
 * ⚠️ Liste NON paginée au contrat : le référentiel renvoie un tableau nu
 * (`list[TypeDocumentOut]`), sans enveloppe `{ items, total, limit, offset }`. Le seul
 * paramètre accepté est `archive` (filtre).
 */
export function listerTypesDocument(params: ParamsTypesDocument = {}, signal?: AbortSignal) {
  return api.get<TypeDocument[]>(`/api/v1/types-document${chaineRequete(params)}`, { signal });
}

/**
 * Templates du Drive parmi lesquels choisir celui d'un type. La liste vient du DRIVE, pas du
 * code : elle bouge dès qu'un membre dépose ou retire un fichier dans « ETIC Docs/Templates »,
 * et elle échoue en 502 quand Google ne répond pas.
 */
export function listerTemplatesDrive(signal?: AbortSignal) {
  return api.get<TemplateDrive[]>("/api/v1/types-document/templates", { signal });
}

/** Lien du dossier « ETIC Docs/Templates », où déposer et retoucher les templates (502 sans
 *  Google). */
export function obtenirDossierTemplates(signal?: AbortSignal) {
  return api.get<DossierTemplates>("/api/v1/types-document/templates/dossier", { signal });
}

/** Création d'un type ; un code déjà pris revient en 409 `conflict`. */
export function creerTypeDocument(corps: TypeDocumentCreation) {
  return api.post<TypeDocument>("/api/v1/types-document", corps);
}

/** Modification partielle, archivage compris (`archive: true`) ; `code` n'est pas modifiable. */
export function modifierTypeDocument(id: number, corps: TypeDocumentMaj) {
  return api.patch<TypeDocument>(`/api/v1/types-document/${id}`, corps);
}

/** Suppression du type ; ses balises restent au référentiel, son template sur le Drive. Un type
 *  qu'un document utilise encore est refusé en 409 (`details.raison = "type_utilise"`), comme
 *  celui dont un avenant perdrait sa qualité avec des balises d'avenant (`balises_hors_avenant`). */
export function supprimerTypeDocument(id: number) {
  return api.delete<null>(`/api/v1/types-document/${id}`);
}

/**
 * Place d'un type parmi les avenants, réglée en une fois : il en reçoit (et lesquels le
 * complètent), il en est un (et ce qu'il complète), ou ni l'un ni l'autre. Refus en 422 sur
 * `types_parents_ids` / `types_avenant_ids`, ou en 409 (`lien_utilise`, `balises_hors_avenant`),
 * message du serveur.
 */
export function configurerAvenants(id: number, corps: AvenantsTypeEcriture) {
  return api.put<TypeDocument>(`/api/v1/types-document/${id}/avenants`, corps);
}

/** Remplacement intégral des balises qu'un type emploie ; 422 sur `balise_ids` (balise
 *  inconnue, balise d'intervenant hors de la famille « intervenant », balise d'avenant sur un
 *  type qui n'en est pas un). L'écran lit ensuite la
 *  sélection sur `TypeDocument.balises_ids`, les définitions dans le référentiel. */
export function remplacerBalisesType(id: number, baliseIds: number[]) {
  const corps: BalisesTypeEcriture = { balise_ids: baliseIds };
  return api.put<Balise[]>(`/api/v1/types-document/${id}/balises`, corps);
}

/** Clés `{{…}}` écrites dans le template du type — ou dans celui retenu pour une étude sous
 *  `typeContrat` —, chacune avec la balise du référentiel qui la porte ; 409 sans template ou
 *  template disparu, 502 quand Google ne répond pas. */
export function lireBalisesTemplate(
  id: number,
  typeContrat: TypeContrat | null = null,
  signal?: AbortSignal,
) {
  return api.get<BalisesTemplate>(
    `/api/v1/types-document/${id}/balises-template${chaineRequete({ type_contrat: typeContrat })}`,
    { signal },
  );
}
