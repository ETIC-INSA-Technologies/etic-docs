import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import {
  agirSignature,
  apercevoirSignature,
  changerStatutDocument,
  importerDocument,
  listerDocuments,
  rattacherLivrable,
  renommerDocument,
  supprimerDocument,
} from "../api/documents";
import { invaliderCles } from "../lib/queryClient";
import type {
  ActionSignature,
  ApercuSignature,
  Document,
  Paginated,
  ParamsDocuments,
  StatutDocument,
} from "../types/api";
import { clesEtudes, invaliderApresSynchro } from "./useEtudes";
import { useListePaginee } from "./useListePaginee";

export const clesDocuments = {
  tout: () => ["documents"] as const,
  liste: () => ["documents", "liste"] as const,
};

/** Relit tout ce qui montre des documents : un document créé, exporté ou changé de statut. */
export function invaliderDocuments(queryClient: QueryClient) {
  invaliderCles(queryClient, clesDocuments.tout());
}

export function useDocuments(filtres: ParamsDocuments) {
  return useListePaginee(clesDocuments.liste(), filtres, listerDocuments);
}

/** Plafond du contrat (`limit ≤ 200`) : une étude compte quelques documents, une seule page
 *  les porte tous. */
const LIMITE_DOCUMENTS_ETUDE = 200;

/**
 * Documents d'UNE étude, en une page, dans l'ordre de leur référencement. Rien n'est lu tant
 * que `etudeId` est `null` : étude pas encore connue (import en cours de saisie), ou liste
 * pas encore affichée (onglet masqué).
 * Clé sous `clesDocuments.liste()` : toute écriture de document la relit.
 */
export function useDocumentsEtude(
  etudeId: number | null,
  filtres: Pick<ParamsDocuments, "statut"> = {},
) {
  const parametres: ParamsDocuments = {
    etude: etudeId ?? undefined,
    ...filtres,
    tri: "created_at",
    sens: "asc",
    limit: LIMITE_DOCUMENTS_ETUDE,
  };
  return useQuery<Paginated<Document>, ErreurApi>({
    queryKey: [...clesDocuments.liste(), parametres],
    queryFn: ({ signal }) => listerDocuments(parametres, signal),
    enabled: etudeId !== null,
  });
}

/** DATA-03 — la transition est validée par le backend ; un refus revient en
 *  409 `invalid_status_transition`. Succès : la liste est relue, pour que le
 *  nouveau statut ET les transitions qu'il ouvre s'affichent. */
export function useChangerStatutDocument() {
  const queryClient = useQueryClient();
  return useMutation<Document, ErreurApi, { id: number; statut: StatutDocument }>({
    mutationFn: ({ id, statut }) => changerStatutDocument(id, statut),
    onSuccess: () => invaliderDocuments(queryClient),
  });
}

/** DATA-04 — suppression d'un document non signé. Succès : les documents sont relus ; pour un
 *  document de livrable, l'étude et ses incohérences aussi — le signalement d'un livrable
 *  orphelin se lève avec son document. Aucun autre ne les touche. Un refus `409` dit un
 *  document qui a changé (signé, envoyé, régénéré) : la liste est relue, sans « Supprimer ». */
export function useSupprimerDocument() {
  const queryClient = useQueryClient();
  return useMutation<null, ErreurApi, { document: Document; confirmation: boolean }>({
    mutationFn: ({ document, confirmation }) => supprimerDocument(document.id, confirmation),
    onError: (erreur) => {
      if (erreur.status === 409) invaliderDocuments(queryClient);
    },
    onSuccess: (_, { document }) => {
      invaliderDocuments(queryClient);
      if (document.livrable) {
        invaliderApresSynchro(queryClient, String(document.etude_id), {
          jsonAJour: true,
          intervenants: false,
        });
      }
    },
  });
}

/** Renommage d'un document : les documents sont relus. */
export function useRenommerDocument() {
  const queryClient = useQueryClient();
  return useMutation<Document, ErreurApi, { id: number; nom: string }>({
    mutationFn: ({ id, nom }) => renommerDocument(id, nom),
    // 409 : document régénéré, renommé par ailleurs ou absent du Drive — la liste est relue.
    onError: (erreur) => {
      if (erreur.status === 409) invaliderDocuments(queryClient);
    },
    onSuccess: () => invaliderDocuments(queryClient),
  });
}

/** MET-20 — rattachement d'un document de livrable à un autre livrable. Succès : les documents
 *  sont relus, et l'étude avec ses incohérences — le signalement d'un orphelin se lève. */
export function useRattacherLivrable() {
  const queryClient = useQueryClient();
  return useMutation<Document, ErreurApi, { id: number; livrableId: string }>({
    mutationFn: ({ id, livrableId }) => rattacherLivrable(id, livrableId),
    onSuccess: (document) => {
      invaliderDocuments(queryClient);
      // Aucune resynchronisation : le JSON et les intervenants ne bougent pas.
      invaliderApresSynchro(queryClient, String(document.etude_id), {
        jsonAJour: true,
        intervenants: false,
      });
    },
  });
}

/**
 * SIG-02 — signataires d'un envoi, lus à l'ouverture de la confirmation. Jamais gardés en cache
 * (`gcTime: 0`) ni relus en fond — hors de `clesDocuments`, qu'une écriture relit : chaque
 * lecture interroge HubSpot et l'annuaire, et nom et e-mail ne servent qu'à cette confirmation
 * (MET-18). Une seconde ouverture relit l'état présent.
 */
export function useApercuSignature(id: number, actif: boolean) {
  return useQuery<ApercuSignature, ErreurApi>({
    queryKey: ["signature-apercu", id],
    queryFn: ({ signal }) => apercevoirSignature(id, signal),
    enabled: actif,
    gcTime: 0,
    staleTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
  });
}

/**
 * SIG-04, SIG-08 — envoi en signature, annulation ou relance. Succès comme refus : la liste est
 * relue — un refus `signature_terminee` dit que le prestataire a clos l'envoi, et le serveur
 * vient d'en appliquer l'issue au document.
 */
export function useActionSignature() {
  const queryClient = useQueryClient();
  return useMutation<Document, ErreurApi, { id: number; action: ActionSignature }>({
    mutationFn: ({ id, action }) => agirSignature(id, action),
    onSettled: () => invaliderDocuments(queryClient),
  });
}

/**
 * ADM-02 — le multipart porte le statut choisi à l'import (décision §15.3) ; sans lui, le
 * serveur refuse en `422`. Succès : la liste est relue, le document importé y apparaît.
 *
 * L'import resynchronise l'étude d'abord (MET-10), même quand il est refusé ensuite : il
 * rend donc caduc tout ce qu'une resynchronisation change, listes d'études et intervenants
 * compris — un contact que HubSpot vient d'associer entre au JSON, donc au filtre par
 * intervenant. L'étude est lue dans le formulaire, qui la porte même quand l'import échoue.
 */
export function useImporterDocument() {
  const queryClient = useQueryClient();
  return useMutation<Document, ErreurApi, FormData>({
    mutationFn: importerDocument,
    // Le premier document déposé crée le dossier Drive de l'étude.
    onSuccess: (document) => {
      invaliderDocuments(queryClient);
      invaliderCles(queryClient, clesEtudes.dossierDrive(String(document.etude_id)));
    },
    onSettled: (_document, _erreur, formulaire) => {
      const etudeId = formulaire.get("etude_id");
      if (typeof etudeId === "string") invaliderApresSynchro(queryClient, etudeId);
    },
  });
}
