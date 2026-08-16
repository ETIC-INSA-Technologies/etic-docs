import { useQuery } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import { listerBalises, listerTypesDocument } from "../api/typesDocument";
import type { Balise, ParamsTypesDocument, TypeDocument } from "../types/api";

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
