/**
 * Mise en forme propre à l'analyse du phasage technique (HUB-07, §5.6).
 *
 * Même règle qu'ailleurs dans la carte : **rien de rédigeable n'est rédigé ici**. L'état et
 * l'écart arrivent avec leur texte (`etat_libelle`, `ecart_libelle`), la comparaison et la
 * consigne d'un écart et le champ d'un manque arrivent rédigés (`comparaison`, `consigne`,
 * `champ_libelle`), et la raison d'un manque est écrite par le serveur.
 *
 * Reste le **choix d'une couleur** pour l'étiquette d'état, affaire de rendu. Les montants et
 * les dates de l'aperçu se mettent en forme dans `format.ts`, comme le reste de la carte.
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
