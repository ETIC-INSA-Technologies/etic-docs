import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import {
  creerTypeDocument,
  listerBalises,
  listerTypesDocument,
  modifierTypeDocument,
  remplacerBalises,
} from "../api/typesDocument";
import type {
  Balise,
  BaliseEcriture,
  ParamsTypesDocument,
  TypeDocument,
  TypeDocumentCreation,
  TypeDocumentMaj,
} from "../types/api";

export const clesTypesDocument = {
  liste: (params: ParamsTypesDocument) => ["types-document", "liste", params] as const,
  balises: (typeId: number) => ["types-document", "balises", typeId] as const,
};

/** Listes NON paginées au contrat : le hook rend un tableau, pas `{ items }`. */
export function useTypesDocument(params: ParamsTypesDocument = {}) {
  return useQuery<TypeDocument[], ApiError>({
    queryKey: clesTypesDocument.liste(params),
    queryFn: ({ signal }) => listerTypesDocument(params, signal),
  });
}

export function useBalises(typeDocumentId: number | null) {
  return useQuery<Balise[], ApiError>({
    queryKey: clesTypesDocument.balises(typeDocumentId ?? -1),
    queryFn: ({ signal }) => listerBalises(typeDocumentId as number, signal),
    enabled: typeDocumentId !== null,
  });
}

/** Invalide tout le référentiel : une écriture change la liste ET ses balises. */
function useInvalidationReferentiel() {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: ["types-document"] });
  };
}

/** ADM-03 — `manage` requis côté serveur ; un code déjà pris revient en 409. */
export function useCreerTypeDocument() {
  const invalider = useInvalidationReferentiel();
  return useMutation<TypeDocument, ApiError, TypeDocumentCreation>({
    mutationFn: creerTypeDocument,
    onSuccess: invalider,
  });
}

/** ADM-03 — modification partielle, désactivation logique comprise (`actif: false`). */
export function useModifierTypeDocument() {
  const invalider = useInvalidationReferentiel();
  return useMutation<TypeDocument, ApiError, { id: number; corps: TypeDocumentMaj }>({
    mutationFn: ({ id, corps }) => modifierTypeDocument(id, corps),
    onSuccess: invalider,
  });
}

/** ADM-03 — remplacement intégral de la liste des balises d'un type (§8.3). */
export function useRemplacerBalises(typeDocumentId: number) {
  const invalider = useInvalidationReferentiel();
  return useMutation<Balise[], ApiError, BaliseEcriture[]>({
    mutationFn: (balises) => remplacerBalises(typeDocumentId, balises),
    onSuccess: invalider,
  });
}
