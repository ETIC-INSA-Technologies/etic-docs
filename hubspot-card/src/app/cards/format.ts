/**
 * Mise en forme des valeurs affichées par la carte.
 *
 * Aucun libellé ici : statuts, provenance et natures d'incohérence arrivent rédigés par le
 * serveur (`*_libelle`), qui tient la seule table de traduction des valeurs stockées en ASCII
 * (`backend/app/core/libelles.py`). Restent la date, que seule la carte sait formater dans la
 * locale de l'utilisateur, et la couleur d'une étiquette, qui est une affaire de rendu.
 */

import type { StatutDocument } from './api/types.ts';

/**
 * Horodatage lisible (MET-08, affiché par HUB-04).
 * Le bac à sable des UI Extensions n'offre aucune garantie de locale ; en cas d'échec on
 * retombe sur la valeur brute plutôt que d'afficher « Invalid Date ».
 */
export function formaterHorodatage(iso: string): string {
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

/** Variante visuelle du `StatusTag` associée à un statut (DATA-03). */
export function varianteStatut(
  statut: StatutDocument,
): 'default' | 'info' | 'success' {
  switch (statut) {
    case 'signe':
      return 'success';
    case 'envoye':
      return 'info';
    case 'brouillon':
      return 'default';
  }
}

/**
 * Nom affiché d'un intervenant (HUB-03) : celui que le serveur vient de lire dans HubSpot, ou, à
 * défaut — HubSpot muet, contact sans prénom ni nom —, son identifiant de contact.
 */
export function nomIntervenant(
  nom: string | null | undefined,
  hubspotContactId: string,
): string {
  return nom ?? `Contact ${hubspotContactId}`;
}
