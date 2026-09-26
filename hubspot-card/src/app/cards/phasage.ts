/**
 * Mise en forme propre à l'analyse du phasage technique (HUB-07, §5.6).
 *
 * Même règle qu'ailleurs dans la carte : **aucun libellé de valeur contrôlée n'est réinventé
 * ici**. L'état et l'écart arrivent avec leur texte (`etat_libelle`, `ecart_libelle`), rédigé
 * par `backend/app/core/libelles.py`, et la raison d'un manque est écrite par le serveur.
 *
 * Restent trois choses que seule la carte peut faire :
 *
 * 1. **traduire un chemin de champ** (`phases[0].intervenants[2].nb_jeh`) en langage métier —
 *    le serveur envoie un chemin parce qu'un écran peut vouloir y pointer, pas une phrase ;
 * 2. **mettre en forme les deux côtés d'un écart**, dont la valeur change de nature selon
 *    l'écart : une liste de noms, un nombre de JEH, un montant ;
 * 3. **choisir une couleur** pour l'étiquette d'état, qui est une affaire de rendu.
 */

import {
  ECART_INTERVENANT_AMBIGU,
  ECART_INTERVENANT_INTROUVABLE,
  ECART_PRIX_TOTAL,
  ETAT_ANALYSE_ABANDONNEE,
  ETAT_ANALYSE_APPLIQUEE,
  ETAT_ANALYSE_ECHOUEE,
  ETAT_ANALYSE_EN_ATTENTE,
  ETAT_ANALYSE_EN_COURS,
  ETAT_ANALYSE_INCOMPLETE,
  ETAT_ANALYSE_PRETE,
} from './api/types.ts';

/** Couleur de l'étiquette d'état. Le texte, lui, est toujours `etat_libelle` (PHA-03). */
export function varianteEtatAnalyse(
  etat: string,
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
    default:
      // Un état ajouté côté backend s'affiche avec son libellé plutôt que de faire planter la
      // carte : il n'a simplement pas encore de couleur.
      return 'default';
  }
}

/**
 * Nom métier d'un **élément de liste** désigné par un index : `phases[0]` → « Phase 1 ».
 * Les index du serveur comptent depuis zéro, ceux qu'on affiche depuis un — c'est le document
 * papier que l'utilisateur a sous les yeux, pas un tableau.
 */
const ELEMENTS_CHAMP: Record<string, string> = {
  phases: 'Phase',
  intervenants: 'Intervenant',
  livrables: 'Livrable',
  elements_client: 'Élément à fournir par le client',
};

/** Nom métier d'un champ ou d'un bloc du résultat d'extraction (§5.4.1). */
const LIBELLES_CHAMP: Record<string, string> = {
  synthese: 'Synthèse',
  description: 'description',
  objectifs: 'objectifs',
  limites: 'limites',
  phases: 'Phases',
  numero: 'numéro',
  titre: 'titre',
  nb_jeh: 'nombre de JEH',
  prix_jeh: 'prix du JEH',
  date_debut: 'date de début',
  date_fin: 'date de fin',
  intervenants: 'intervenants',
  prenom: 'prénom',
  nom: 'nom',
  livrables: 'Livrables',
  elements_client: 'Éléments à fournir par le client',
  fonctionnalites: 'fonctionnalités',
  utilisation: 'utilisation',
  ressources: 'ressources',
  format: 'format',
};

/** `nb_jeh`, `phases[0]`… : le nom du segment et, s'il y en a un, son index (base zéro). */
const SEGMENT = /^([A-Za-z_]\w*)(?:\[(\d+)\])?$/;

/**
 * Traduit le chemin d'un manque en une phrase lisible :
 * `phases[0].intervenants[2].nb_jeh` → « Phase 1 — Intervenant 3 — nombre de JEH ».
 *
 * Aucun segment n'est obligatoire d'être connu : un chemin que cette table n'attend pas
 * s'affiche avec ses noms bruts plutôt que de disparaître. Un manque non traduit reste un
 * manque à corriger — le masquer serait pire que l'afficher imparfaitement (NFR-06).
 */
export function libelleChampManquant(champ: string): string {
  const segments = champ
    .split('.')
    .map((brut) => {
      const trouve = SEGMENT.exec(brut.trim());
      if (!trouve) {
        return brut.trim();
      }
      const nom = trouve[1];
      const index = trouve[2];
      if (!index) {
        return LIBELLES_CHAMP[nom] ?? nom;
      }
      return `${ELEMENTS_CHAMP[nom] ?? nom} ${Number(index) + 1}`;
    })
    .filter((segment) => segment.length > 0);
  return segments.length > 0 ? segments.join(' — ') : champ;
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

/** Texte affiché quand un côté de la comparaison n'a pas de contrepartie. */
const SANS_CONTREPARTIE: Record<string, string> = {
  [ECART_INTERVENANT_INTROUVABLE]: 'Aucun contact associé ne porte ce nom',
  [ECART_INTERVENANT_AMBIGU]: 'Plusieurs contacts associés portent ce nom',
};

/**
 * Met en forme l'un des deux côtés d'un écart (PHA-04). La nature de la valeur dépend de
 * l'écart : une **liste de noms** pour un rapprochement d'intervenant, un **nombre de JEH** ou
 * un **montant** pour les totaux. Le code de l'écart est donc nécessaire pour ne pas afficher
 * un prix sans son unité.
 *
 * `null` côté HubSpot n'est pas « zéro » : c'est l'absence de contrepartie, et le texte le dit.
 */
export function formaterValeurEcart(ecart: string, valeur: unknown): string {
  if (Array.isArray(valeur)) {
    return valeur.length > 0
      ? valeur.map((element) => String(element)).join(', ')
      : (SANS_CONTREPARTIE[ecart] ?? '—');
  }
  if (valeur === null || valeur === undefined) {
    return SANS_CONTREPARTIE[ecart] ?? 'Non renseigné';
  }
  if (typeof valeur === 'number') {
    return ecart === ECART_PRIX_TOTAL
      ? formaterMontant(valeur)
      : formaterNombre(valeur);
  }
  return String(valeur);
}
