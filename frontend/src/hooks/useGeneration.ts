import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import {
  confirmerRetribution,
  exporterPdf,
  genererDocument,
  simulerGeneration,
} from "../api/generation";
import type {
  ApercuGeneration,
  Document,
  FenetreRetribution,
  GenerationEcriture,
  GenerationSimulation,
  RetributionEcriture,
} from "../types/api";

/**
 * Génération des documents depuis l'admin — ADM-06, GEN-03 à GEN-08.
 *
 * Les quatre actions sont des `POST` : ce sont des MUTATIONS, y compris la simulation, qui
 * n'écrit aucun document mais **resynchronise** l'étude au passage (MET-10). D'où
 * l'invalidation du JSON d'étude après chacune : l'onglet voisin afficherait sinon un
 * payload et une fraîcheur périmés.
 */

/** Ce que toute action de génération rend caduc : le JSON de l'étude (resynchronisé), ses
 *  incohérences avec la transaction, et la liste des documents pour celles qui en créent. */
function useInvalidationEtude(etudeId: string) {
  const queryClient = useQueryClient();
  return (documentsAussi: boolean) => {
    void queryClient.invalidateQueries({ queryKey: ["etudes", "json", etudeId] });
    void queryClient.invalidateQueries({ queryKey: ["incoherences"] });
    if (documentsAussi) void queryClient.invalidateQueries({ queryKey: ["documents"] });
  };
}

/** Corps d'une action de génération, sans l'étude : elle vient du hook, jamais de l'écran. */
export interface CibleGeneration {
  type_document_id: number;
  /** Intervenant du document (MET-16) : posé pour la seule famille `intervenant`, refusé
   *  partout ailleurs — l'écran ne l'envoie donc que là. */
  hubspot_contact_id?: string | null;
}

/**
 * GEN-04, GEN-06, GEN-08 — l'aperçu, avant toute tentative.
 *
 * `onSettled` : la resynchronisation a lieu même quand l'aperçu se solde par un refus
 * (HubSpot muet, étude incohérente), et le JSON affiché à côté a pu changer.
 */
export function useSimulerGeneration(etudeId: string) {
  const invalider = useInvalidationEtude(etudeId);
  return useMutation<ApercuGeneration, ApiError, CibleGeneration>({
    mutationFn: (cible) =>
      simulerGeneration({ etude_id: Number(etudeId), ...cible } satisfies GenerationSimulation),
    onSettled: () => invalider(false),
  });
}

/**
 * GEN-03 — la génération, la seule de ces actions qui crée un document.
 *
 * Succès : la liste des documents change (l'explorateur, et la carte de la transaction).
 * Échec : la resynchronisation a tout de même eu lieu, d'où le même `onSettled`.
 */
export function useGenererDocument(etudeId: string) {
  const invalider = useInvalidationEtude(etudeId);
  return useMutation<Document, ApiError, CibleGeneration & { confirmation: boolean }>({
    mutationFn: (corps) =>
      genererDocument({ etude_id: Number(etudeId), ...corps } satisfies GenerationEcriture),
    onSettled: () => invalider(true),
  });
}

/**
 * GEN-08 — confirmation des taux de rétribution.
 *
 * Elle écrit dans le JSON d'étude (c'est l'une des trois seules voies d'écriture hors de
 * l'éditeur, MET-17) : le payload affiché par l'onglet voisin est donc à relire.
 */
export function useConfirmerRetribution(etudeId: string) {
  const invalider = useInvalidationEtude(etudeId);
  return useMutation<FenetreRetribution, ApiError, RetributionEcriture["taux"]>({
    mutationFn: (taux) =>
      confirmerRetribution({ etude_id: Number(etudeId), taux, confirmation: true }),
    onSettled: () => invalider(false),
  });
}

/**
 * GEN-05 — export PDF d'un document généré.
 *
 * N'écrit rien du JSON d'étude : seul le document change, avec son PDF rattaché. La réponse
 * porte le document à jour (`pdf_drive_file_id`, `lien_pdf`), que l'écran affiche tel quel.
 */
export function useExporterPdf() {
  const queryClient = useQueryClient();
  return useMutation<Document, ApiError, number>({
    mutationFn: exporterPdf,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
}
