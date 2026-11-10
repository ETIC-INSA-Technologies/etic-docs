/**
 * Analyse du phasage technique — page de dépôt (AUTH-09) et admin (ADM-06).
 *
 * Deux surfaces, un seul contrat : toutes les routes rendent la MÊME forme
 * (`AnalysePhasage`, `EtatPhasage`). Un écran qui sait afficher l'état après un
 * dépôt sait l'afficher après une revérification, sans second aller-retour.
 *
 * ⚠️ `lireContexteDepot` et `deposerAvecJeton` sont les SEULS appels de tout le
 * front qui ne s'appuient pas sur la session : le jeton du lien porte à lui seul
 * l'authentification, et le serveur ne rend rien d'autre que le contexte de
 * l'étude et l'analyse qu'il vient d'ouvrir — ni le nom de l'étude, ni son
 * identifiant d'étude. La page de dépôt n'a rien d'autre à afficher de l'étude,
 * et ce n'est pas un oubli.
 */
import type {
  AnalysePhasage,
  ContexteDepot,
  ContexteEcriture,
  CorrectionAnalyseEcriture,
  EtatPhasage,
  JetonDepotEcriture,
  LancementDocumentEcriture,
  RepartitionEcriture,
} from "../types/api";
import { api, DELAI_LONG } from "./client";

/**
 * Taille maximale d'un phasage. Miroir de la borne du serveur
 * (`TAILLE_MAX_PHASAGE_OCTETS`) : la contrôler ici évite de CONSOMMER le lien de
 * dépôt — à usage unique — pour un fichier que le serveur refusera de toute façon.
 */
export const TAILLE_MAX_PHASAGE_OCTETS = 20 * 1024 * 1024;

/** La même borne, telle que l'interface l'écrit (« 20 Mo »). */
export const TAILLE_MAX_PHASAGE_LIBELLE = `${TAILLE_MAX_PHASAGE_OCTETS / (1024 * 1024)} Mo`;

/** Filtre de la zone de dépôt d'un phasage (`FileDropZone`, react-dropzone) — confort
 *  seulement : le serveur refuse tout ce qui n'est pas un PDF. */
export const ACCEPTER_PHASAGE = { "application/pdf": [".pdf"] };

/** Longueur maximale d'un contexte complémentaire (PHA-05) : au-delà, le serveur
 *  refuse le corps en 422, avant tout appel au fournisseur d'IA. */
export const TAILLE_MAX_CONTEXTE = 4000;

/**
 * `POST /api/v1/phasage/depot` — dépôt depuis la page ouverte par le lien (AUTH-09).
 *
 * Le jeton est réclamé AVANT tout dépôt : il fixe l'étude et le membre, et il est
 * **consommé dès qu'il est présenté**. Un refus ultérieur (fichier non conforme,
 * HubSpot injoignable) ne le rend pas — l'utilisateur doit redemander un lien
 * depuis la carte. C'est la principale surprise possible de ce parcours, et
 * l'écran doit la dire.
 */
export function deposerAvecJeton(formulaire: FormData) {
  return api.post<AnalysePhasage>("/api/v1/phasage/depot", formulaire, DELAI_LONG);
}

/**
 * `POST /api/v1/phasage/depot/contexte` — le contexte de l'étude du lien, pour pré-remplir la
 * page de dépôt (PHA-01). Le jeton est vérifié SANS être consommé : le lien sert encore au
 * dépôt. C'est la seule donnée d'étude que la page reçoit.
 */
export function lireContexteDepot(jeton: string, signal?: AbortSignal) {
  const corps: JetonDepotEcriture = { jeton };
  return api.post<ContexteDepot>("/api/v1/phasage/depot/contexte", corps, { signal });
}

/**
 * `POST /api/v1/phasage` — dépôt depuis l'admin (ADM-06), multipart
 * `fichier` + `etude_id` + `reprise`, et `contexte` (PHA-01) : le contexte de l'étude, que
 * la première analyse reçoit et qui remplace le précédent — comme sur la page de dépôt.
 *
 * `reprise: true` est la « reprise de zéro » de PHA-05 : sans elle, un dépôt sur
 * une étude qui a déjà une analyse ouverte revient en 409 `analyse_deja_ouverte`.
 */
export function deposerDepuisAdmin(formulaire: FormData) {
  return api.post<AnalysePhasage>("/api/v1/phasage", formulaire, DELAI_LONG);
}

/**
 * `POST /api/v1/phasage/{etude_id}/document` — lance l'analyse d'un document de l'étude (PC, CE
 * ou BC), choisi dans `documents_analysables` : aucun fichier n'est déposé. `contexte` remplace
 * celui de l'étude, et son absence l'efface ; `reprise` remplace une analyse ouverte.
 */
export function lancerDepuisDocument(etudeId: string, corps: LancementDocumentEcriture) {
  return api.post<AnalysePhasage>(
    `/api/v1/phasage/${encodeURIComponent(etudeId)}/document`,
    corps,
    DELAI_LONG,
  );
}

/** `GET /api/v1/phasage/{etude_id}` — état courant, manques, écarts et, dans le
 *  seul état `prete`, l'aperçu. `analyse: null` est le cas de départ, pas une erreur. */
export function getEtatPhasage(etudeId: string, signal?: AbortSignal) {
  return api.get<EtatPhasage>(`/api/v1/phasage/${encodeURIComponent(etudeId)}`, { signal });
}

/** PHA-05 — recontrôle la cohérence du résultat conservé, **sans appel à l'IA** :
 *  la correction a eu lieu dans HubSpot, le travail déjà fait n'est pas refait. */
export function reverifierPhasage(etudeId: string) {
  return api.post<AnalysePhasage>(`/api/v1/phasage/${encodeURIComponent(etudeId)}/reverifier`);
}

/** PHA-05 — range la répartition des JEH saisie (une liste par phase, dans l'ordre), puis
 *  recontrôle sans appel à l'IA. 422 sur `phases` si une phase ne tombe pas juste. */
export function repartirPhasage(etudeId: string, phases: RepartitionEcriture["phases"]) {
  const corps: RepartitionEcriture = { phases };
  return api.post<AnalysePhasage>(
    `/api/v1/phasage/${encodeURIComponent(etudeId)}/repartir`,
    corps,
  );
}

/** PHA-06, PHA-10 — corrige les phases (et leur répartition des JEH), les livrables, les
 *  éléments client ou la synthèse d'une analyse — ou, sur une convention cadre, sa synthèse et
 *  son type de client —, avant confirmation. Rien n'est écrit au JSON
 *  d'étude ; refus en 409 `correction_incoherente` si la transaction contredit la correction. */
export function corrigerPhasage(etudeId: string, corps: CorrectionAnalyseEcriture) {
  return api.post<AnalysePhasage>(`/api/v1/phasage/${encodeURIComponent(etudeId)}/corriger`, corps);
}

/** PHA-05 — le fournisseur reprend le résultat conservé et le document à la
 *  lumière d'un contexte rédigé par l'utilisateur. L'analyse repasse `en_cours`. */
export function completerPhasage(etudeId: string, contexte: string) {
  const corps: ContexteEcriture = { contexte };
  return api.post<AnalysePhasage>(
    `/api/v1/phasage/${encodeURIComponent(etudeId)}/completer`,
    corps,
  );
}

/** PHA-06 — la confirmation : écrit les blocs de provenance phasage du JSON
 *  d'étude. Refusée en 409 si un écart est apparu depuis l'aperçu. */
export function appliquerPhasage(etudeId: string) {
  return api.post<AnalysePhasage>(
    `/api/v1/phasage/${encodeURIComponent(etudeId)}/appliquer`,
    undefined,
    DELAI_LONG,
  );
}

/** Ferme l'analyse sans rien écrire : l'étude peut de nouveau en recevoir une.
 *  Le résultat et le document restent jusqu'au dépôt suivant, qui les remplace (§15.40). */
export function abandonnerPhasage(etudeId: string) {
  return api.post<AnalysePhasage>(`/api/v1/phasage/${encodeURIComponent(etudeId)}/abandonner`);
}
