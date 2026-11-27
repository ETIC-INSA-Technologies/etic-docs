/** Études et JSON d'étude (ARCHITECTURE.md §7 ; ADM-05, MET-06/07/08/09). */
import type {
  ClientsConnus,
  ContenuCorrigeable,
  CorrectionContenu,
  CorrectionContenuEcriture,
  CorrectionEtude,
  Etude,
  EtudeCreation,
  FenetreRetribution,
  FraisEtude,
  FraisSaisis,
  EtudeJson,
  EtudeJsonEcriture,
  EtudeJsonSimulationEcriture,
  EtudeListe,
  IntervenantsConnus,
  Paginated,
  ParamsEtudes,
  SimulationEtudeJson,
} from "../types/api";
import { chaineRequete } from "@etic-insa/auth";
import { api } from "./client";

/**
 * Forme d'un identifiant d'étude (cahier §5.1.1) : 4 chiffres pour une CE ou
 * une CC, numéro de CC suivi du numéro de bon de commande pour un BC (`41171`).
 * Miroir du contrôle serveur : une saisie qui ne s'y conforme pas n'est jamais
 * envoyée comme filtre.
 */
const MOTIF_IDENTIFIANT_ETUDE = /^[0-9]{4}(?:[1-9][0-9]*)?$/;

export function estIdentifiantEtude(saisie: string): boolean {
  return MOTIF_IDENTIFIANT_ETUDE.test(saisie);
}

/** Filtres DÉRIVÉS du contrat : `numero` (identifiant exact), `hubspot_deal_id` et
 *  `type_contrat` — répétable, il INCLUT les types cités et exclut donc les autres.
 *  Les périodes (`signature_du`/`_au`, `fin_etude_du`/`_au`, bornes incluses, dates
 *  `AAAA-MM-JJ`) et `intervenant` (identifiant de contact HubSpot exact) portent sur le
 *  JSON d'étude : une étude sans JSON en est exclue. */
export function listerEtudes(filtres: ParamsEtudes, signal?: AbortSignal) {
  return api.get<Paginated<EtudeListe>>(`/api/v1/etudes${chaineRequete(filtres)}`, { signal });
}

/** Intervenants des JSON d'étude, avec leur nom HubSpot — options du filtre `intervenant`.
 *  HubSpot indisponible, les noms manquent et `sources_indisponibles` le dit. */
export function listerIntervenants(signal?: AbortSignal) {
  return api.get<IntervenantsConnus>("/api/v1/etudes/intervenants", { signal });
}

/** Clients du JSON de l'étude, avec leur nom HubSpot lu à l'appel. HubSpot indisponible,
 *  les noms manquent et `sources_indisponibles` le dit. */
export function listerClients(id: string, signal?: AbortSignal) {
  return api.get<ClientsConnus>(`/api/v1/etudes/${encodeURIComponent(id)}/clients`, { signal });
}

/**
 * Création de l'étude d'une transaction HubSpot (§5.1.1).
 *
 * Seul l'identifiant de transaction est envoyé : nom, type de contrat et
 * identifiant d'étude sont LUS DANS HUBSPOT par le serveur. Un formulaire qui
 * les proposerait deviendrait une seconde voie d'attribution de l'identifiant.
 */
export function creerEtude(hubspotDealId: string) {
  const corps: EtudeCreation = { hubspot_deal_id: hubspotDealId };
  return api.post<Etude>("/api/v1/etudes", corps);
}

export function getEtude(id: string, signal?: AbortSignal) {
  return api.get<Etude>(`/api/v1/etudes/${encodeURIComponent(id)}`, { signal });
}

/** Options d'une suppression d'étude. */
export interface OptionsSuppressionEtude {
  /** Retire aussi les références de ses documents (réponse à la seconde question). */
  confirmation: boolean;
  /** Met aussi le dossier Drive de l'étude à la corbeille. */
  corbeilleDrive: boolean;
}

/**
 * Suppression de l'étude d'ETIC Docs — HubSpot n'est pas touché ; son dossier Drive part
 * à la corbeille avec `corbeilleDrive`, et reste en place sinon.
 *
 * Une étude qui référence des documents répond d'abord `422` sur `confirmation`
 * (type `confirmation_requise`, `details.documents`) : la même demande, rejouée avec
 * `confirmation`, les retire avec elle. Une convention cadre qui encadre encore des
 * bons de commande est refusée, confirmation ou non.
 */
export function supprimerEtude(id: string, { confirmation, corbeilleDrive }: OptionsSuppressionEtude) {
  const params = {
    confirmation: confirmation || undefined,
    corbeille_drive: corbeilleDrive || undefined,
  };
  return api.delete<null>(`/api/v1/etudes/${encodeURIComponent(id)}${chaineRequete(params)}`);
}

/** Une édition du JSON : la saisie et la version sur laquelle elle a été faite — toujours
 *  connue ici, l'éditeur n'existant que pour une étude qui a déjà un JSON. */
export type EditionEtudeJson = EtudeJsonSimulationEcriture & { updated_at_lu: string };

export function getEtudeJson(id: string, signal?: AbortSignal) {
  return api.get<EtudeJson>(`/api/v1/etudes/${encodeURIComponent(id)}/json`, { signal });
}

/**
 * `POST /api/v1/etudes/{id}/json/simulation` — ce que l'enregistrement produirait,
 * SANS rien écrire (MET-17).
 *
 * Premier temps du parcours d'édition libre : le serveur valide, recalcule et
 * confronte la saisie à la transaction, puis rend le payload tel qu'il serait
 * persisté, les incohérences que la modification créerait, et les sources dont
 * le contrôle n'a PAS pu être fait. Aucune écriture, aucune entrée d'audit.
 *
 * `sources_indisponibles` non vide et `incoherences_prevues` vide ne veut PAS
 * dire « aucun écart » : le contrôle n'a simplement pas eu lieu, et l'écran doit
 * le dire autrement.
 *
 * `updated_at_lu` est le verrou optimiste : le `updated_at` du JSON sur lequel la
 * saisie a commencé, recopié TEL QUEL (jamais reformaté par `Date` : les
 * microsecondes comptent). JSON écrit depuis → `409` `json_modifie_entre_temps`.
 */
export function simulerEtudeJson(id: string, edition: EditionEtudeJson) {
  const corps: EtudeJsonSimulationEcriture = edition;
  return api.post<SimulationEtudeJson>(
    `/api/v1/etudes/${encodeURIComponent(id)}/json/simulation`,
    corps,
  );
}

/**
 * `PUT /api/v1/etudes/{id}/json` — édition libre CONFIRMÉE (ADM-05, MET-17).
 *
 * L'administrateur modifie tout bloc ; sa correction tient jusqu'à ce que la
 * source du bloc le réécrive (resynchronisation, application d'un phasage).
 * Le serveur valide contre le schéma Pydantic versionné (MET-07) et RECALCULE
 * les champs calculés (MET-06) : toute valeur envoyée pour `prix_phase`,
 * `prix_total`, `nb_jeh_total` ou `jeh_par_intervenant` est ignorée, tout comme
 * l'identité de l'étude, que le serveur dérive de la transaction.
 *
 * `confirmation: true` est EXIGÉ par le serveur : sans lui, rien n'est
 * enregistré. La confirmation n'est donc jamais une politesse d'interface — elle
 * fait partie du contrat, et ce qu'elle annonce vient de `simulerEtudeJson`.
 *
 * `payload` est un objet libre AU CONTRAT (`payload: dict`) : la validation
 * métier appartient au serveur, qui répond `json_schema_invalid` (422) avec le
 * détail des champs fautifs. Le typer plus finement ici ferait refuser côté
 * front des payloads que le serveur sait rejeter en expliquant pourquoi.
 *
 * Même verrou optimiste que la simulation (`updated_at_lu`).
 */
export function enregistrerEtudeJson(id: string, edition: EditionEtudeJson) {
  const corps: EtudeJsonEcriture = { ...edition, confirmation: true };
  return api.put<EtudeJson>(`/api/v1/etudes/${encodeURIComponent(id)}/json`, corps);
}

/* -- Actions de la carte, depuis l'admin (ADM-06) ------------------------------------------- */

const chemin = (id: string, suite: string) =>
  `/api/v1/etudes/${encodeURIComponent(id)}/${suite}`;

/** Dossier Drive de l'étude, cherché et jamais créé : `lien` vaut `null` avant le premier
 *  dépôt. `502` si Drive ne répond pas. */
export function getDossierDrive(id: string, signal?: AbortSignal) {
  return api.get<{ lien: string | null }>(chemin(id, "dossier-drive"), { signal });
}

/** Frais de l'étude et leur règle effective. La lecture resynchronise (MET-10) : `502` /
 *  `409` possibles. */
export function lireFrais(id: string) {
  return api.post<FraisEtude>(chemin(id, "frais/lecture"));
}

/** Fixe la règle de chaque frais (§15.39) et écrit les montants dans HubSpot. */
export function fixerFrais(id: string, saisies: FraisSaisis) {
  return api.put<FraisEtude>(chemin(id, "frais"), saisies);
}

/** Taux de rétribution des intervenants. La lecture resynchronise (MET-10). */
export function lireRetribution(id: string) {
  return api.post<FenetreRetribution>(chemin(id, "retribution/lecture"));
}

/** Confirme les taux cités (GEN-08) ; un taux inhabituel est accepté et signalé. */
export function confirmerRetribution(
  id: string,
  taux: { hubspot_contact_id: string; taux_pourcent: number }[],
) {
  return api.put<FenetreRetribution>(chemin(id, "retribution"), { taux, confirmation: true });
}

/** Corrections d'incohérence proposées (une par transaction et par sens), sans appel HubSpot. */
export function listerCorrections(id: string, signal?: AbortSignal) {
  return api.get<CorrectionEtude[]>(chemin(id, "corrections"), { signal });
}

/** Applique la correction choisie : sa transaction et son action. */
export function corrigerEtude(
  id: string,
  correction: Pick<CorrectionEtude, "hubspot_deal_id" | "action">,
) {
  return api.post<Etude>(chemin(id, "corriger"), {
    hubspot_deal_id: correction.hubspot_deal_id,
    action: correction.action,
  });
}

/** GEN-17 hors génération — phases, livrables et éléments client en vigueur, à corriger ;
 *  `corrections: null` sans phase à corriger. Lecture en base seule. */
export function lireContenuCorrigeable(id: string, signal?: AbortSignal) {
  return api.get<ContenuCorrigeable>(chemin(id, "contenu/correction"), { signal });
}

/** Écrit la correction du contenu (JSON d'étude, et HubSpot pour les phases), confirmée. */
export function corrigerContenu(id: string, corps: CorrectionContenuEcriture) {
  return api.post<CorrectionContenu>(chemin(id, "contenu/correction"), corps);
}

/** MET-09 — refusée en 409 tant que l'étude est incohérente avec sa transaction. */
export function resynchroniserEtude(id: string) {
  return api.post<EtudeJson>(`/api/v1/etudes/${encodeURIComponent(id)}/resynchroniser`);
}
