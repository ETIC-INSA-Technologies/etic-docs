/**
 * Mise en forme propre à l'analyse du phasage technique (HUB-07, §5.6).
 *
 * Même règle qu'ailleurs dans la carte : **rien de rédigeable n'est rédigé ici**. L'état et
 * l'écart arrivent avec leur texte (`etat_libelle`, `ecart_libelle`), la comparaison et la
 * consigne d'un écart et l'intitulé d'un manque arrivent rédigés (`comparaison`, `consigne`,
 * `element_libelle`), et la raison d'un manque est écrite par le serveur.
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
  type RepartitionPhasage,
  type ResultatAnalyse,
} from './api/types.ts';
import type { PhaseServie } from './corrections.ts';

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

/**
 * Les phases du résultat d'une analyse incomplète, dans la forme que l'éditeur corrige. Le
 * résultat ne porte pas la répartition des JEH : elle vient de la saisie de répartition de
 * l'analyse, quand la transaction a plusieurs intervenants.
 */
export function phasesDuResultat(
  resultat: ResultatAnalyse,
  repartition: RepartitionPhasage | null,
): PhaseServie[] {
  return resultat.phases.map((phase) => ({
    numero: phase.numero,
    titre: phase.titre,
    description: phase.description,
    offerte: phase.offerte,
    optionnelle: phase.optionnelle,
    nb_jeh: phase.nb_jeh,
    prix_jeh: phase.prix_jeh,
    semaine_debut: phase.semaine_debut,
    semaine_fin: phase.semaine_fin,
    intervenants:
      repartition?.phases.find((reparties) => reparties.numero === phase.numero)
        ?.intervenants ?? [],
  }));
}
