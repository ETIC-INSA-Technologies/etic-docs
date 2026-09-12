/**
 * Mise en forme des valeurs affichées par la carte.
 *
 * Convention du projet : les **valeurs stockées** sont en ASCII sans accent
 * (`envoye`, `signe`, `hubspot` — ARCHITECTURE.md §3.6) ; les **messages utilisateur** sont en
 * français correct. La traduction des unes vers les autres se fait ici, en un seul endroit.
 */

import type { StatutDocument } from './api/types.ts';

/**
 * Horodatage lisible (MET-08, affiché par HUB-04).
 * Le bac à sable des UI Extensions n'offre aucune garantie de locale ; en cas d'échec on
 * retombe sur la valeur brute plutôt que d'afficher « Invalid Date ».
 */
export function formaterHorodatage(iso: string | null | undefined): string {
  if (!iso) {
    return 'jamais synchronisé';
  }
  try {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) {
      return iso;
    }
    return new Intl.DateTimeFormat('fr-FR', {
      dateStyle: 'short',
      timeStyle: 'short',
    }).format(date);
  } catch {
    return iso;
  }
}

/** Provenance de la dernière synchronisation (MET-08 ; valeurs `SYNC_SOURCES`). */
export function libelleProvenance(source: string | null | undefined): string {
  switch (source) {
    case 'hubspot':
      return 'HubSpot';
    case 'admin':
      return 'admin ETIC Docs';
    case null:
    case undefined:
    case '':
      return 'provenance inconnue';
    default:
      return source;
  }
}

/** Libellé d'un statut de document (DATA-03). */
export function libelleStatut(statut: string | null | undefined): string {
  switch (statut) {
    case 'brouillon':
      return 'Brouillon';
    case 'envoye':
      return 'Envoyé';
    case 'signe':
      return 'Signé';
    case null:
    case undefined:
    case '':
      return 'Statut inconnu';
    default:
      // DATA-03 prévoit des statuts extensibles : un statut inconnu de la carte s'affiche tel
      // quel plutôt que d'être masqué ou de faire échouer le rendu.
      return statut;
  }
}

/** Variante visuelle du `StatusTag` associée à un statut. */
export function varianteStatut(
  statut: string | null | undefined,
): 'default' | 'info' | 'success' | 'warning' {
  switch (statut as StatutDocument) {
    case 'signe':
      return 'success';
    case 'envoye':
      return 'info';
    case 'brouillon':
      return 'default';
    default:
      return 'warning';
  }
}

/**
 * Libellé d'un document : nom de fichier si présent, sinon code du type, sinon repli explicite.
 *
 * Le référentiel des types n'est pas encore servi (ADM-03) : la carte affiche donc le **code**
 * (`CE`, `FA`…) et non un libellé long, plutôt que d'inventer une traduction que le serveur
 * seul possède.
 */
export function libelleDocument(
  nomFichier: string | null | undefined,
  typeCode: string | null | undefined,
): string {
  return nomFichier || typeCode || 'Document sans nom';
}
