import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import {
  creerTypeDocument,
  listerBalises,
  listerSourcesBalises,
  listerTemplatesDrive,
  listerTypesDocument,
  modifierTypeDocument,
  remplacerBalises,
  remplacerParents,
  supprimerTypeDocument,
} from "../api/typesDocument";
import { invaliderCles } from "../lib/queryClient";
import { invaliderDocuments } from "./useDocuments";
import type {
  Balise,
  BaliseEcriture,
  ParamsTypesDocument,
  SourceBalise,
  TemplateDrive,
  TypeDocument,
  TypeDocumentCreation,
  TypeDocumentMaj,
} from "../types/api";

const clesTypesDocument = {
  toutListe: () => ["types-document", "liste"] as const,
  liste: (params: ParamsTypesDocument) => ["types-document", "liste", params] as const,
  toutBalises: () => ["types-document", "balises"] as const,
  balises: (typeId: number) => ["types-document", "balises", typeId] as const,
  sources: () => ["types-document", "sources-balises"] as const,
  templates: () => ["types-document", "templates"] as const,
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

/**
 * ADM-03, GEN-02 — catalogue des sources proposables pour une balise.
 *
 * Il vit dans le code du serveur et ne change qu'avec un déploiement : il est donc gardé
 * pour la session plutôt que relu à chaque ouverture de l'éditeur. Aucune invalidation ne
 * le vise — une écriture de balises ne le modifie pas.
 */
export function useSourcesBalises() {
  return useQuery<SourceBalise[], ApiError>({
    queryKey: clesTypesDocument.sources(),
    queryFn: ({ signal }) => listerSourcesBalises(signal),
    staleTime: Infinity,
  });
}

/**
 * ADM-03 — templates du Drive proposables pour un type (§8.3).
 *
 * Deux choix qui tiennent à l'origine de cette liste, le Drive et non le code :
 *
 * • `staleTime` court, là où le catalogue des sources est gardé pour la session : un membre
 *   qui vient de déposer un template dans « ETIC Docs/Templates » doit le voir apparaître en
 *   rouvrant l'écran, sans recharger l'application ;
 * • `retry: false`, seule exception à la politique commune (une reprise sur 5xx) : la liste
 *   est un CONFORT, et le reste du formulaire se remplit sans elle. Attendre une reprise ne
 *   ferait que retarder l'état dégradé et le bouton « Réessayer », que le membre déclenche
 *   lui-même quand Google est revenu.
 *
 * Aucune écriture du référentiel ne l'invalide : associer un template ne change pas le Drive.
 */
export function useTemplatesDrive() {
  return useQuery<TemplateDrive[], ApiError>({
    queryKey: clesTypesDocument.templates(),
    queryFn: ({ signal }) => listerTemplatesDrive(signal),
    staleTime: 30_000,
    retry: false,
  });
}

/**
 * Invalide le référentiel : une écriture change la liste ET les balises d'un type.
 *
 * Le catalogue des sources en est exclu : il vit dans le code du serveur, aucune écriture
 * de l'admin ne le modifie, et le relire à chaque enregistrement serait un appel pour rien.
 * La liste des templates aussi : elle vit sur le Drive, et associer un template n'y ajoute ni
 * n'y retire de fichier — la relire coûterait un appel Google par enregistrement (§14.3).
 */
function useInvalidationReferentiel() {
  const queryClient = useQueryClient();
  return () => {
    invaliderCles(queryClient, clesTypesDocument.toutListe(), clesTypesDocument.toutBalises());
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

/** ADM-03 — modification partielle, archivage compris (`archive: true`). */
export function useModifierTypeDocument() {
  const invalider = useInvalidationReferentiel();
  return useMutation<TypeDocument, ApiError, { id: number; corps: TypeDocumentMaj }>({
    mutationFn: ({ id, corps }) => modifierTypeDocument(id, corps),
    onSuccess: invalider,
  });
}

/** ADM-03 — suppression d'un type : ses balises quittent le cache sans être relues (elles
 *  répondraient 404), la liste est relue. */
export function useSupprimerTypeDocument() {
  const queryClient = useQueryClient();
  return useMutation<null, ApiError, number>({
    mutationFn: supprimerTypeDocument,
    onSuccess: (_, id) => {
      queryClient.removeQueries({ queryKey: clesTypesDocument.balises(id) });
      invaliderCles(queryClient, clesTypesDocument.toutListe());
    },
  });
}

/** Types qu'un type d'avenant complète (§5.3). Les documents sont relus aussi : les avenants
 *  qu'ils proposent (`types_avenant_possibles`) dépendent de ces liens. */
export function useRemplacerParents() {
  const queryClient = useQueryClient();
  const invalider = useInvalidationReferentiel();
  return useMutation<TypeDocument, ApiError, { id: number; typeParentIds: number[] }>({
    mutationFn: ({ id, typeParentIds }) => remplacerParents(id, typeParentIds),
    onSuccess: () => {
      invalider();
      invaliderDocuments(queryClient);
    },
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
