/**
 * Génération des documents depuis la fiche d'une étude — ADM-06, GEN-03 à GEN-07 (§5.5).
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
 * l'attend et l'avenant suggéré.
 *
 * Le taux de rétribution (GEN-08) ne se règle pas ici : comme les frais, il se fixe depuis la
 * carte HubSpot. L'admin l'affiche, et l'éditeur du JSON (MET-17) reste sa voie d'écriture.
 */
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
  TypeClientGeneration,
} from "../types/api";
import { api, DELAI_LONG } from "./client";

/**
 * GEN-04, GEN-06 — ce que la génération produirait, **sans rien créer**.
 *
 * C'est l'écran de vérité avant de générer, et le seul aller-retour dont il a besoin : il y
 * lit ce qui manque et ce qui serait remplacé. Aucun fichier, aucune ligne en base — mais une
 * **resynchronisation** a lieu (MET-10) : l'aperçu annonce ce que la génération ferait
 * maintenant, d'où les mêmes refus qu'elle quand HubSpot est muet ou que l'étude est
 * incohérente.
 */
export function simulerGeneration(corps: GenerationSimulation) {
  return api.post<ApercuGeneration>("/api/v1/generation/simulation", corps, DELAI_LONG);
}

/**
 * GEN-17 — enregistre la correction des phases et des livrables, À PART et AVANT la
 * génération : le JSON d'étude est écrit, la réponse porte l'aperçu recalculé et les
 * incohérences que la correction crée, annoncées (MET-17) ; l'aperçu dit si la génération
 * reste possible (MET-10).
 */
export function corrigerAvantGeneration(corps: CorrectionGenerationEcriture) {
  return api.post<CorrectionGeneration>("/api/v1/generation/correction", corps, DELAI_LONG);
}

/**
 * GEN-18 — enregistre l'acompte d'une PC, CE ou BC (actif ou non, et son pourcentage) AVANT
 * la génération, et rend l'aperçu recalculé de la même cible : l'écran remplace le sien par
 * celui-là, sans seconde vérification. Précédé d'une resynchronisation, comme l'aperçu.
 */
export function enregistrerAcompte(corps: AcompteGeneration) {
  return api.post<ApercuGeneration>("/api/v1/generation/acompte", corps, DELAI_LONG);
}

/**
 * GEN-14 — enregistre le type de client de l'étude (particulier ou entreprise) AVANT la
 * génération, et rend l'aperçu recalculé de la même cible, comme l'acompte.
 */
export function enregistrerTypeClient(corps: TypeClientGeneration) {
  return api.post<ApercuGeneration>("/api/v1/generation/type-client", corps, DELAI_LONG);
}

/**
 * GEN-13 — enregistre sur l'étude si l'échéancier dessine les lignes de recette, AVANT la
 * génération, et rend l'aperçu recalculé de la même cible, comme le type de client.
 */
export function enregistrerRecettes(corps: RecettesGeneration) {
  return api.post<ApercuGeneration>("/api/v1/generation/recettes", corps, DELAI_LONG);
}

/**
 * GEN-20 — enregistre la description et les objectifs d'une convention cadre AVANT la
 * génération, et rend l'aperçu recalculé de la même cible, comme le type de client.
 */
export function enregistrerSyntheseCc(corps: SyntheseCcGeneration) {
  return api.post<ApercuGeneration>("/api/v1/generation/synthese-cc", corps, DELAI_LONG);
}

/**
 * GEN-03 — copie le template, remplace les balises et référence le document en brouillon.
 *
 * `confirmation: true` ne sert qu'à **un** cas : régénérer un document envoyé ou signé
 * (GEN-06). Le remplacement d'un brouillon généré n'en demande pas, et la poser sans
 * qu'elle soit due ne change rien — l'écran ne la pose donc que lorsque l'aperçu l'annonce.
 * `sans_photo: true` de même, envoyé seulement quand l'aperçu porte la demande `sans_photo`
 * (GEN-19).
 */
export function genererDocument(corps: GenerationEcriture) {
  return api.post<DocumentGenere>("/api/v1/generation", corps, DELAI_LONG);
}

/**
 * GEN-05 — export PDF **à la demande**, à côté du document et rattaché à lui.
 *
 * Réservé à un document **généré** : un fichier importé par un membre n'est pas un document
 * natif Google et le serveur refuse en 409. Un second export remplace le précédent, dont le
 * fichier part à la corbeille du Drive.
 */
export function exporterPdf(documentId: number) {
  return api.post<Document>(`/api/v1/documents/${documentId}/pdf`, undefined, DELAI_LONG);
}
