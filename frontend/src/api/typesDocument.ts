/** Référentiel des types de documents et de leurs balises (ADM-03, §8.3). */
import type {
  Balise,
  BaliseEcriture,
  BalisesRemplacement,
  ParamsTypesDocument,
  TypeDocument,
  TypeDocumentCreation,
  TypeDocumentMaj,
} from "../types/api";
import { api, queryString } from "./client";

/**
 * ⚠️ Ces deux listes ne sont PAS paginées au contrat : le référentiel renvoie
 * un tableau nu (`list[TypeDocumentOut]`, `list[BaliseOut]`), sans enveloppe
 * `{ items, total, limit, offset }` et sans `limit`/`offset`. Le seul
 * paramètre accepté est `actifs_seulement`.
 */
export function listerTypesDocument(params: ParamsTypesDocument = {}, signal?: AbortSignal) {
  const qs = queryString({ actifs_seulement: params.actifs_seulement });
  return api.get<TypeDocument[]>(`/api/v1/types-document${qs}`, { signal });
}

export function listerBalises(typeDocumentId: number, signal?: AbortSignal) {
  return api.get<Balise[]>(`/api/v1/types-document/${typeDocumentId}/balises`, { signal });
}

/** ADM-03 — création d'un type ; un code déjà pris revient en 409 `conflict`. */
export function creerTypeDocument(corps: TypeDocumentCreation) {
  return api.post<TypeDocument>("/api/v1/types-document", corps);
}

/** ADM-03 — la désactivation est logique (`actif: false`), jamais une suppression ;
 *  `code` n'est pas modifiable au contrat. Aucune route `DELETE` n'existe. */
export function modifierTypeDocument(id: number, corps: TypeDocumentMaj) {
  return api.patch<TypeDocument>(`/api/v1/types-document/${id}`, corps);
}

/**
 * ADM-03 — remplacement INTÉGRAL de la liste des balises d'un type (§8.3).
 *
 * `PUT`, pas un CRUD unitaire : l'administrateur édite une liste, et un
 * remplacement atomique évite les états intermédiaires incohérents entre deux
 * appels. Le Lot 1 ne stocke que la définition des balises ; leur résolution en
 * valeurs relève du Lot 2.
 */
export function remplacerBalises(typeDocumentId: number, balises: BaliseEcriture[]) {
  const corps: BalisesRemplacement = { balises };
  return api.put<Balise[]>(`/api/v1/types-document/${typeDocumentId}/balises`, corps);
}
