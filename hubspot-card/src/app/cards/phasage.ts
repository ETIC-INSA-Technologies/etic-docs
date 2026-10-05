/**
 * Mise en forme propre à l'analyse du phasage technique (HUB-07, §5.6).
 *
 * Même règle qu'ailleurs dans la carte : **rien de rédigeable n'est rédigé ici**. L'état et
 * l'écart arrivent avec leur texte (`etat_libelle`, `ecart_libelle`), les deux côtés d'un écart
 * et le champ d'un manque arrivent rédigés (`etic_docs`, `hubspot`, `champ_libelle`), et la
 * raison d'un manque est écrite par le serveur.
 *
 * Restent le **choix d'une couleur** pour l'étiquette d'état, affaire de rendu, et la mise en
 * forme des montants et des dates de l'aperçu.
 */

import {
  ETAT_ANALYSE_ABANDONNEE,
  ETAT_ANALYSE_APPLIQUEE,
  ETAT_ANALYSE_ECHOUEE,
  ETAT_ANALYSE_EN_ATTENTE,
  ETAT_ANALYSE_EN_COURS,
  ETAT_ANALYSE_INCOMPLETE,
  ETAT_ANALYSE_PRETE,
  type EtatAnalyse,
} from './api/types.ts';

/** Couleur de l'étiquette d'état. Le texte, lui, est toujours `etat_libelle` (PHA-03). */
export function varianteEtatAnalyse(
  etat: EtatAnalyse,
): 'danger' | 'warning' | 'info' | 'success' | 'default' {
  switch (etat) {
    case ETAT_ANALYSE_EN_COURS:
      return 'info';
    case ETAT_ANALYSE_INCOMPLETE:
    case ETAT_ANALYSE_EN_ATTENTE:
      return 'warning';
    case ETAT_ANALYSE_PRETE:
    case ETAT_ANALYSE_APPLIQUEE:
      return 'success';
    case ETAT_ANALYSE_ECHOUEE:
      return 'danger';
    case ETAT_ANALYSE_ABANDONNEE:
      return 'default';
  }
}

/** Nombre à la française, décimales comprises quand il y en a (JEH entiers, montants non). */
function formaterNombre(valeur: number): string {
  try {
    return new Intl.NumberFormat('fr-FR', {
      maximumFractionDigits: 2,
    }).format(valeur);
  } catch {
    return String(valeur);
  }
}

/** Montant en euros — les prix du JSON d'étude sont tous en euros (§5.4.1). */
export function formaterMontant(valeur: number): string {
  return `${formaterNombre(valeur)} €`;
}

/**
 * Date seule (`YYYY-MM-DD`) des phases du phasage : `formaterHorodatage` y ajouterait une heure
 * que le document ne donne pas. Une valeur illisible est rendue telle quelle.
 */
export function formaterDate(iso: string): string {
  try {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) {
      return iso;
    }
    return new Intl.DateTimeFormat('fr-FR', { dateStyle: 'short' }).format(
      date,
    );
  } catch {
    return iso;
  }
}
