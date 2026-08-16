/** Référentiel des types de documents et de leurs balises (ADM-03, §8.3).
 *  CRUD stubbé côté backend au Lot 1 : les écritures répondent 501. */
import type {
  Balise,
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

/** ADM-03 — stub backend au Lot 1. */
export function creerTypeDocument(corps: TypeDocumentCreation) {
  return api.post<TypeDocument>("/api/v1/types-document", corps);
}

/** ADM-03 — stub backend au Lot 1. La désactivation est logique (`actif: false`),
 *  jamais une suppression ; `code` n'est pas modifiable au contrat. */
export function modifierTypeDocument(id: number, corps: TypeDocumentMaj) {
  return api.patch<TypeDocument>(`/api/v1/types-document/${id}`, corps);
}
