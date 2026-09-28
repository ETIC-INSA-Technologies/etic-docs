/**
 * Génération des documents depuis la fiche d'une étude — ADM-06, GEN-03 à GEN-08 (§5.5).
 *
 * L'admin et la carte HubSpot appellent les mêmes services et reçoivent les mêmes formes ;
 * elles ne diffèrent que par la façon de désigner l'étude — sa clé technique ici,
 * l'identifiant de la transaction pour la carte, qui ne connaît que HubSpot.
 *
 * L'étude voyage dans le CORPS et non dans le chemin : la génération n'est pas une
 * sous-ressource d'une étude mais une action qui en désigne une. Ne pas « corriger » ces
 * chemins en `/etudes/{id}/documents`.
 *
 * Rien d'affichable n'est laissé à l'écran à reconstituer : une donnée manquante arrive
 * avec sa provenance et la phrase qui dit où la corriger, une régénération avec l'issue qui
 * l'attend et l'avenant suggéré, la fenêtre de rétribution pré-remplie avec ses seuils.
 */
import type {
  ApercuGeneration,
  Document,
  FenetreRetribution,
  GenerationEcriture,
  GenerationSimulation,
  RetributionEcriture,
} from "../types/api";
import { api } from "./client";

/**
 * GEN-04, GEN-06, GEN-08 — ce que la génération produirait, **sans rien créer**.
 *
 * C'est l'écran de vérité avant de générer, et le seul aller-retour dont il a besoin : il y
 * lit ce qui manque, ce qui serait remplacé et, pour la famille commerciale, la fenêtre de
 * rétribution. Aucun fichier, aucune ligne en base — mais une **resynchronisation** a lieu
 * (MET-10) : l'aperçu annonce ce que la génération ferait maintenant, d'où les mêmes refus
 * qu'elle quand HubSpot est muet ou que l'étude est incohérente.
 */
export function simulerGeneration(corps: GenerationSimulation) {
  return api.post<ApercuGeneration>("/api/v1/generation/simulation", corps);
}

/**
 * GEN-03 — copie le template, remplace les balises et référence le document en brouillon.
 *
 * `confirmation: true` ne sert qu'à **un** cas : régénérer un document envoyé ou signé
 * (GEN-06). Le remplacement d'un brouillon généré n'en demande pas, et la poser sans
 * qu'elle soit due ne change rien — l'écran ne la pose donc que lorsque l'aperçu l'annonce.
 */
export function genererDocument(corps: GenerationEcriture) {
  return api.post<Document>("/api/v1/generation", corps);
}

/**
 * GEN-08 — écrit dans le JSON d'étude le taux de chaque intervenant et rend la fenêtre
 * à jour.
 *
 * `confirmation: true` est exigé : sans lui, rien n'est enregistré et le serveur refuse en
 * 422 sur le champ `confirmation`. Un intervenant omis garde le taux enregistré — la
 * fenêtre ne remet pas à zéro ce qu'elle n'a pas montré.
 */
export function confirmerRetribution(corps: RetributionEcriture) {
  return api.post<FenetreRetribution>("/api/v1/generation/retribution", corps);
}

/**
 * GEN-05 — export PDF **à la demande**, à côté du document et rattaché à lui.
 *
 * Réservé à un document **généré** : un fichier importé par un membre n'est pas un document
 * natif Google et le serveur refuse en 409. Un second export remplace le précédent, dont le
 * fichier part à la corbeille du Drive.
 */
export function exporterPdf(documentId: number) {
  return api.post<Document>(`/api/v1/documents/${documentId}/pdf`);
}
