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
  type ContexteCarte,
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
    case ETAT_ANALYSE_PRETE:
      return 'info';
    case ETAT_ANALYSE_INCOMPLETE:
    case ETAT_ANALYSE_EN_ATTENTE:
      return 'warning';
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

/**
 * Ce qui distingue à l'écran l'analyse d'une convention cadre (§5.6) — sa CC seule, sa synthèse
 * et son type de client, ni phase ni montant — de celle d'un phasage ou d'un document
 * commercial. Choisi une fois depuis le contexte (`parcoursAnalyse`), puis passé tel quel.
 */
export interface ParcoursAnalyse {
  /** Le parcours réduit d'une CC : son aperçu, sa correction et son contenu ont leur forme. */
  conventionCadre: boolean;
  /** Titre de la fenêtre de la page de dépôt. */
  titreDepot: string;
  deposer: string;
  deposerNouveau: string;
  lecture: string;
  enCours: string;
  corriger: string;
  exemplePrecision: string;
  appliquer: string;
}

const PARCOURS_PHASAGE: ParcoursAnalyse = {
  conventionCadre: false,
  titreDepot: 'Déposer un document à analyser',
  deposer: 'Déposer un document',
  deposerNouveau: 'Déposer un nouveau document',
  lecture: 'Lecture de l’analyse…',
  enCours: 'Analyse du document en cours…',
  corriger:
    'Modifiez vous-même les phases, les livrables et les éléments client avant d’appliquer.',
  exemplePrecision:
    'Scinde la phase 2 en deux : développement (semaines 5 à 8) puis recette (semaines 9 à 11).',
  appliquer:
    'Remplace la synthèse, les phases, les livrables et les éléments client de l’étude.',
};

const PARCOURS_CONVENTION_CADRE: ParcoursAnalyse = {
  conventionCadre: true,
  titreDepot: 'Déposer la convention cadre',
  deposer: 'Déposer la convention cadre',
  deposerNouveau: 'Déposer une nouvelle convention cadre',
  lecture: 'Lecture de l’analyse…',
  enCours: 'Analyse de la convention cadre en cours…',
  corriger:
    'Modifiez vous-même la description, les objectifs et le type de client avant d’appliquer.',
  exemplePrecision:
    'Les objectifs sont ceux de l’article 1 : reprends-les un par un, sans les résumer.',
  appliquer:
    'Remplace la description, les objectifs et le type de client de l’étude.',
};

/** Le parcours d'une étude, d'après son contexte : une étude qui n'attend pas de phasage est
 *  une convention cadre, dont l'analyse ne lit qu'elle (§5.6). Sans étude, celui du phasage —
 *  l'onglet n'est alors pas affiché. */
export function parcoursAnalyse(
  contexte: Pick<ContexteCarte, 'etude' | 'phasage_attendu'> | null,
): ParcoursAnalyse {
  return contexte?.etude && !contexte.phasage_attendu
    ? PARCOURS_CONVENTION_CADRE
    : PARCOURS_PHASAGE;
}
