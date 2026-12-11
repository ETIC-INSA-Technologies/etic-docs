import { useIsMutating, useMutation, useQueryClient } from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import {
  corrigerAvantGeneration,
  enregistrerAcompte,
  enregistrerRecettes,
  enregistrerSyntheseCc,
  enregistrerTypeClient,
  exporterPdf,
  genererDocument,
  simulerGeneration,
} from "../api/generation";
import type {
  AcompteGeneration,
  ApercuGeneration,
  CorrectionGeneration,
  CorrectionGenerationEcriture,
  Document,
  DocumentGenere,
  GenerationEcriture,
  GenerationSimulation,
  RecettesGeneration,
  SyntheseCcGeneration,
  TypeClient,
  TypeClientGeneration,
} from "../types/api";
import { invaliderDocuments } from "./useDocuments";
import { invaliderCles } from "../lib/queryClient";
import { clesEtudes, invaliderApresSynchro } from "./useEtudes";

/**
 * Génération des documents depuis l'admin — ADM-06, GEN-03 à GEN-08.
 *
 * Les cinq actions sont des `POST` : ce sont des MUTATIONS, y compris la simulation, qui
 * n'écrit aucun document mais **resynchronise** l'étude au passage (MET-10). D'où
 * l'invalidation du JSON d'étude après chacune : l'onglet voisin afficherait sinon un
 * payload et une fraîcheur périmés.
 */

/** Ce que toute action de génération rend caduc : ce que la resynchronisation change, et pour
 *  celles qui créent un document, la liste des documents et le dossier Drive (le premier
 *  document le crée). Les options des intervenants (une lecture HubSpot de toutes les études)
 *  ne sont relues que pour la vérification et la génération : les fenêtres (acompte, type de
 *  client, correction) ne touchent pas aux personnes. */
function useInvalidationEtude(etudeId: string) {
  const queryClient = useQueryClient();
  return ({ documents = false, intervenants = true } = {}) => {
    invaliderApresSynchro(queryClient, etudeId, { intervenants });
    if (documents) {
      invaliderDocuments(queryClient);
      invaliderCles(queryClient, clesEtudes.dossierDrive(etudeId));
    }
  };
}

/** Invalidation d'une fenêtre de l'aperçu : ni documents, ni options des intervenants. */
const FENETRE = { intervenants: false } as const;

/** Clé commune aux actions de génération d'une étude, suivie de celle de l'action. */
function cleGeneration(etudeId: string, action?: string) {
  return action === undefined ? ["generation", etudeId] : ["generation", etudeId, action];
}

/**
 * Vrai tant qu'une action de génération de l'étude est en vol, quelle qu'elle soit :
 * vérification, acompte, type de client, correction ou génération. Chacune remplace l'aperçu
 * ou part de lui ; deux à la fois, la réponse arrivée en dernier ferait foi, quel que soit
 * l'ordre des demandes.
 */
export function useGenerationOccupee(etudeId: string): boolean {
  return useIsMutating({ mutationKey: cleGeneration(etudeId) }) > 0;
}

/** Corps d'une action de génération, sans l'étude : elle vient du hook, jamais de l'écran.
 *  L'intervenant (MET-16) et le livrable (MET-20) ne sont posés qu'en réponse à une demande
 *  de l'aperçu, refusés partout ailleurs — l'écran ne les envoie donc que là. */
export type CibleGeneration = Omit<GenerationSimulation, "etude_id">;

/**
 * GEN-04, GEN-06, GEN-08 — l'aperçu, avant toute tentative.
 *
 * `onSettled` : la resynchronisation a lieu même quand l'aperçu se solde par un refus
 * (HubSpot muet, étude incohérente), et le JSON affiché à côté a pu changer.
 */
export function useSimulerGeneration(etudeId: string) {
  const invalider = useInvalidationEtude(etudeId);
  return useMutation<ApercuGeneration, ErreurApi, CibleGeneration>({
    mutationKey: cleGeneration(etudeId, "simulation"),
    mutationFn: (cible) =>
      simulerGeneration({ etude_id: Number(etudeId), ...cible } satisfies GenerationSimulation),
    onSettled: () => invalider(),
  });
}

/** Choix de la fenêtre d'acompte (GEN-18). */
export type ChoixAcompte = Pick<AcompteGeneration, "actif" | "pourcentage">;

/**
 * GEN-18 — l'acompte d'une PC, CE ou BC, enregistré avant la génération. La réponse est
 * l'aperçu recalculé ; comme la vérification, l'enregistrement resynchronise l'étude et écrit
 * son JSON : d'où l'invalidation, réussite ou refus.
 */
export function useEnregistrerAcompte(etudeId: string) {
  const invalider = useInvalidationEtude(etudeId);
  return useMutation<ApercuGeneration, ErreurApi, CibleGeneration & ChoixAcompte>({
    mutationKey: cleGeneration(etudeId, "acompte"),
    mutationFn: (corps) =>
      enregistrerAcompte({ etude_id: Number(etudeId), ...corps } satisfies AcompteGeneration),
    onSettled: () => invalider(FENETRE),
  });
}

/**
 * GEN-14 — le type de client de l'étude, enregistré avant la génération. La réponse est
 * l'aperçu recalculé ; l'enregistrement resynchronise et écrit le JSON, comme l'acompte.
 */
export function useEnregistrerTypeClient(etudeId: string) {
  const invalider = useInvalidationEtude(etudeId);
  return useMutation<ApercuGeneration, ErreurApi, CibleGeneration & { type_client: TypeClient }>({
    mutationKey: cleGeneration(etudeId, "type_client"),
    mutationFn: (corps) =>
      enregistrerTypeClient({
        etude_id: Number(etudeId),
        ...corps,
      } satisfies TypeClientGeneration),
    onSettled: () => invalider(FENETRE),
  });
}

/**
 * GEN-13 — les lignes de recette de l'échéancier, choix de l'étude enregistré avant la
 * génération. La réponse est l'aperçu recalculé, comme pour le type de client.
 */
export function useEnregistrerRecettes(etudeId: string) {
  const invalider = useInvalidationEtude(etudeId);
  return useMutation<ApercuGeneration, ErreurApi, CibleGeneration & { recettes: boolean }>({
    mutationKey: cleGeneration(etudeId, "recettes"),
    mutationFn: (corps) =>
      enregistrerRecettes({ etude_id: Number(etudeId), ...corps } satisfies RecettesGeneration),
    onSettled: () => invalider(FENETRE),
  });
}

/** Saisie de la fenêtre de synthèse d'une convention cadre (GEN-20). */
type SaisieSyntheseCc = Pick<SyntheseCcGeneration, "description" | "objectifs">;

/**
 * GEN-20 — la description et les objectifs d'une convention cadre, enregistrés avant la
 * génération. La réponse est l'aperçu recalculé ; l'enregistrement écrit le JSON d'étude.
 */
export function useEnregistrerSyntheseCc(etudeId: string) {
  const invalider = useInvalidationEtude(etudeId);
  return useMutation<ApercuGeneration, ErreurApi, CibleGeneration & SaisieSyntheseCc>({
    mutationKey: cleGeneration(etudeId, "synthese_cc"),
    mutationFn: (corps) =>
      enregistrerSyntheseCc({
        etude_id: Number(etudeId),
        ...corps,
      } satisfies SyntheseCcGeneration),
    onSettled: () => invalider(FENETRE),
  });
}

/**
 * GEN-17 — la correction des phases et des livrables, enregistrée avant la génération. Elle
 * écrit le JSON d'étude : l'onglet voisin le relit.
 */
export function useCorrigerAvantGeneration(etudeId: string) {
  const invalider = useInvalidationEtude(etudeId);
  return useMutation<
    CorrectionGeneration,
    ErreurApi,
    Omit<CorrectionGenerationEcriture, "etude_id">
  >({
    mutationKey: cleGeneration(etudeId, "correction"),
    mutationFn: (corps) =>
      corrigerAvantGeneration({
        etude_id: Number(etudeId),
        ...corps,
      } satisfies CorrectionGenerationEcriture),
    onSettled: () => invalider(FENETRE),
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
  return useMutation<
    DocumentGenere,
    ErreurApi,
    CibleGeneration & { confirmation: boolean; sans_photo?: true; forcer?: true }
  >({
    mutationKey: cleGeneration(etudeId, "generation"),
    mutationFn: (corps) =>
      genererDocument({ etude_id: Number(etudeId), ...corps } satisfies GenerationEcriture),
    onSettled: () => invalider({ documents: true }),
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
  return useMutation<Document, ErreurApi, number>({
    mutationFn: exporterPdf,
    onSuccess: () => invaliderDocuments(queryClient),
  });
}
