/** Référentiel des types de documents et de leurs balises (ADM-03, §8.3). */
import type {
  Balise,
  BaliseEcriture,
  BalisesRemplacement,
  ParamsTypesDocument,
  SourceBalise,
  TemplateDrive,
  TypeDocument,
  TypeDocumentCreation,
  TypeDocumentMaj,
  TypesParentsEcriture,
} from "../types/api";
import { api, queryString } from "./client";

/**
 * ⚠️ Ces deux listes ne sont PAS paginées au contrat : le référentiel renvoie
 * un tableau nu (`list[TypeDocumentOut]`, `list[BaliseOut]`), sans enveloppe
 * `{ items, total, limit, offset }` et sans `limit`/`offset`. Le seul
 * paramètre accepté est `archive` (filtre).
 */
export function listerTypesDocument(params: ParamsTypesDocument = {}, signal?: AbortSignal) {
  return api.get<TypeDocument[]>(`/api/v1/types-document${queryString(params)}`, { signal });
}

export function listerBalises(typeDocumentId: number, signal?: AbortSignal) {
  return api.get<Balise[]>(`/api/v1/types-document/${typeDocumentId}/balises`, { signal });
}

/**
 * ADM-03, GEN-02 — catalogue des données qu'une balise peut afficher.
 *
 * C'est ce qui rend le choix d'une source GUIDÉ : chaque entrée porte le chemin à
 * enregistrer, son libellé lisible, sa provenance et les formats qu'elle admet. Une source
 * hors catalogue est refusée à l'enregistrement — l'écran n'a donc pas à la laisser saisir.
 * Le catalogue vit dans le code du serveur : il ne change qu'avec un déploiement.
 */
export function listerSourcesBalises(signal?: AbortSignal) {
  return api.get<SourceBalise[]>("/api/v1/types-document/sources-balises", { signal });
}

/**
 * ADM-03 — templates du Drive parmi lesquels choisir celui d'un type (§8.3).
 *
 * Même geste que le catalogue des sources — le serveur propose, l'écran choisit — mais une
 * différence qui change tout : cette liste-ci vient du DRIVE, pas du code. Elle bouge dès
 * qu'un membre dépose ou retire un fichier dans « ETIC Docs/Templates », et elle échoue en
 * 502 quand Google ne répond pas. L'écran doit donc la relire, et rester utilisable sans elle.
 */
export function listerTemplatesDrive(signal?: AbortSignal) {
  return api.get<TemplateDrive[]>("/api/v1/types-document/templates", { signal });
}

/** ADM-03 — création d'un type ; un code déjà pris revient en 409 `conflict`. */
export function creerTypeDocument(corps: TypeDocumentCreation) {
  return api.post<TypeDocument>("/api/v1/types-document", corps);
}

/** ADM-03 — modification partielle, archivage compris (`archive: true`) ; `code` n'est pas
 *  modifiable au contrat. */
export function modifierTypeDocument(id: number, corps: TypeDocumentMaj) {
  return api.patch<TypeDocument>(`/api/v1/types-document/${id}`, corps);
}

/** ADM-03 — suppression du type et de ses balises ; le template reste sur le Drive. Un type
 *  qu'un document utilise encore est refusé en 409 (`details.raison = "type_utilise"`). */
export function supprimerTypeDocument(id: number) {
  return api.delete<null>(`/api/v1/types-document/${id}`);
}

/**
 * ADM-03 — remplacement INTÉGRAL de la liste des balises d'un type (§8.3).
 *
 * `PUT`, pas un CRUD unitaire : l'administrateur édite une liste, et un
 * remplacement atomique évite les états intermédiaires incohérents entre deux
 * appels. Ce référentiel porte la définition des balises ; leur résolution en
 * valeurs appartient à la génération (GEN-02, §5.5), leur source et leur format
 * à ADM-03.
 */
export function remplacerBalises(typeDocumentId: number, balises: BaliseEcriture[]) {
  const corps: BalisesRemplacement = { balises };
  return api.put<Balise[]>(`/api/v1/types-document/${typeDocumentId}/balises`, corps);
}

/**
 * Types qu'un type d'avenant complète, en remplacement intégral (§5.3) ; vide : il n'est plus
 * un avenant. Refus en 422 sur `type_parent_ids` (lui-même, un avenant, famille incompatible)
 * ou en 409 (`lien_type_deja_parent`, `lien_utilise`), message rédigé par le serveur.
 */
export function remplacerParents(typeDocumentId: number, typeParentIds: number[]) {
  const corps: TypesParentsEcriture = { type_parent_ids: typeParentIds };
  return api.put<TypeDocument>(`/api/v1/types-document/${typeDocumentId}/parents`, corps);
}
