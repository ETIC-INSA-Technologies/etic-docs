/**
 * Éditeur des phases, des livrables et des éléments client — GEN-17, GEN-16, PHA-06, MET-20 : la
 * saisie, sans React.
 *
 * Un même éditeur (`components/corrections/EditeurCorrections.tsx`) sert la fenêtre de génération,
 * qui corrige le JSON d'étude, et l'aperçu d'une analyse de phasage prête, qui corrige son résultat
 * avant confirmation. Les règles sont celles du serveur :
 *
 * - dans la fenêtre de génération, une phase se corrige **à sa place** (ni ajout ni retrait).
 *   L'aperçu d'une analyse en ajoute et en retire (2026-10-27) : chaque phase dit de quelle phase
 *   en place elle vient (`origine`), et les phases restent numérotées dans leur ordre,
 *   rattachements suivis (`renumeroter`). Une phase est facturée, offerte ou en option — jamais
 *   offerte et optionnelle à la fois (GEN-16) ;
 * - sur l'aperçu d'une analyse seulement, le prix du JEH d'une phase se corrige (PHA-04) : vide,
 *   c'est le prix par défaut des paramètres ;
 * - la répartition de ses JEH fait partie de la phase (PHA-05) : à plusieurs, chacun a son
 *   `StepperInput`, et seule cette saisie part ; un intervenant seul réalise tous les JEH, que le
 *   serveur lui donne. Une somme qui ne tombe pas juste est annoncée à la génération, refusée sur
 *   une analyse ;
 * - un livrable garde l'identifiant que le serveur a servi, **jamais affiché** ; un livrable ajouté
 *   n'en a pas, le serveur l'attribue (MET-20) ;
 * - un élément à fournir par le client est rattaché aux phases où il est nécessaire, au moins une
 *   (GEN-16). Sans phase, il s'enregistre, et la génération est refusée tant qu'il n'est pas
 *   rattaché — comme un livrable sans phase.
 */

import type {
  CorrectionsEnvoyees,
  ElementClientCorrige,
  LivrableCorrige,
  PhaseCorrigee,
} from './api/client.ts';
import type { JehIntervenant } from './api/types.ts';
import { arrondirCentime } from './format.ts';

export type StatutPhase = 'facturee' | 'offerte' | 'optionnelle';

export const OPTIONS_STATUT_PHASE: { label: string; value: StatutPhase }[] = [
  { label: 'Facturée', value: 'facturee' },
  { label: 'Offerte', value: 'offerte' },
  { label: 'En option', value: 'optionnelle' },
];

/** Une phase servie : celle d'une demande de génération, ou celle de l'aperçu d'une analyse. */
export interface PhaseServie {
  numero: number;
  titre: string;
  description: string | null;
  offerte: boolean;
  optionnelle: boolean;
  /** `null` : le document ne le dit pas (résultat d'une analyse incomplète, PHA-10). */
  nb_jeh: number | null;
  /** Prix du JEH : servi par l'aperçu d'une analyse, pas par une demande de génération. */
  prix_jeh?: number | null;
  semaine_debut: number | null;
  semaine_fin: number | null;
  intervenants: JehIntervenant[];
}

/**
 * Le prix du JEH, quand l'éditeur le corrige (l'aperçu d'une analyse, PHA-04) : le prix par défaut
 * des paramètres et les phases qui le reçoivent — leur champ part vide. `defaut` est `null` quand
 * aucune phase ne le reçoit : le serveur ne le sert qu'avec son avertissement.
 */
export interface PrixJehCorrigeable {
  defaut: number | null;
  phases: readonly number[];
}

/** Copie de `PRIX_JEH_MAXIMUM` (`backend/app/core/constants.py`) : au-delà, le serveur refuse. */
export const PRIX_JEH_MAXIMUM = 5000;

/** Un livrable servi ; l'aperçu d'une analyse n'en sert pas l'identifiant. */
export interface LivrableServi {
  id?: string | null;
  nom: string;
  format: string | null;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  phase: number | null;
}

export interface PhaseSaisie {
  /** Clé d'affichage stable : le numéro change quand une phase est retirée avant elle. */
  cle: string;
  /** Numéro de la phase servie qu'elle corrige ; `null` : phase ajoutée. */
  origine: number | null;
  numero: number;
  titre: string;
  description: string;
  statut: StatutPhase;
  /** `null` : champ vidé, à remplir avant l'envoi. */
  nbJeh: number | null;
  /** Prix du JEH saisi ; `null` : le prix par défaut. Envoyé seulement s'il est corrigeable. */
  prixJeh: number | null;
  semaineDebut: number | null;
  semaineFin: number | null;
  /** JEH par intervenant, quand plusieurs se partagent la phase. */
  repartition: Record<string, number>;
}

export interface LivrableSaisi {
  /** Clé d'affichage stable : un livrable ajouté n'a pas d'identifiant. */
  cle: string;
  id: string | null;
  nom: string;
  format: string;
  fonctionnalites: string;
  utilisation: string;
  ressources: string;
  phase: number | null;
}

/** Un élément à fournir par le client servi (GEN-16). */
export interface ElementClientServi {
  nom: string;
  format: string | null;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  phases: number[];
}

export interface ElementClientSaisi {
  /** Clé d'affichage stable : un élément n'a pas d'identifiant. */
  cle: string;
  nom: string;
  format: string;
  fonctionnalites: string;
  utilisation: string;
  ressources: string;
  /** Numéros des phases où l'élément est nécessaire, dans l'ordre des phases. */
  phases: number[];
}

function statutDe(phase: PhaseServie): StatutPhase {
  if (phase.offerte) {
    return 'offerte';
  }
  return phase.optionnelle ? 'optionnelle' : 'facturee';
}

/** Un nombre saisi ramené à un entier positif ou nul ; `null` pour un champ vidé ou illisible.
 *  Seule lecture d'un champ de JEH, ici comme dans la saisie de la répartition. */
export function entierOuNul(valeur: number | null | undefined): number | null {
  return typeof valeur === 'number' && Number.isFinite(valeur)
    ? Math.max(0, Math.round(valeur))
    : null;
}

/** Un montant saisi ramené au centime ; `null` pour un champ vidé ou illisible. */
export function montantOuNul(valeur: number | null | undefined): number | null {
  return typeof valeur === 'number' && Number.isFinite(valeur)
    ? arrondirCentime(valeur)
    : null;
}

/** Le prix servi d'une phase, ou `null` quand c'est le prix par défaut : le champ part vide. */
function prixInitial(
  phase: PhaseServie,
  prix: PrixJehCorrigeable | null,
): number | null {
  if (prix === null || prix.phases.includes(phase.numero)) {
    return null;
  }
  return phase.prix_jeh ?? null;
}

export function phasesInitiales(
  phases: readonly PhaseServie[],
  intervenants: readonly string[],
  prix: PrixJehCorrigeable | null = null,
): PhaseSaisie[] {
  return phases.map((phase) => {
    const repartition: Record<string, number> = {};
    for (const contact of intervenants) {
      repartition[contact] =
        phase.intervenants.find(
          (entree) => entree.hubspot_contact_id === contact,
        )?.nb_jeh ?? 0;
    }
    return {
      cle: `servie-${phase.numero}`,
      origine: phase.numero,
      numero: phase.numero,
      titre: phase.titre,
      description: phase.description ?? '',
      statut: statutDe(phase),
      nbJeh: phase.nb_jeh,
      prixJeh: prixInitial(phase, prix),
      semaineDebut: phase.semaine_debut,
      semaineFin: phase.semaine_fin,
      repartition,
    };
  });
}

export function livrablesInitiaux(
  livrables: readonly LivrableServi[],
): LivrableSaisi[] {
  return livrables.map((livrable, rang) => ({
    cle: livrable.id ?? `servi-${rang}`,
    id: livrable.id ?? null,
    nom: livrable.nom,
    format: livrable.format ?? '',
    fonctionnalites: livrable.fonctionnalites ?? '',
    utilisation: livrable.utilisation ?? '',
    ressources: livrable.ressources ?? '',
    phase: livrable.phase,
  }));
}

let compteurNouveaux = 0;

/** Une phase ajoutée, en dernier : facturée, sans origine — le serveur la crée. */
export function nouvellePhase(
  numero: number,
  intervenants: readonly string[],
): PhaseSaisie {
  compteurNouveaux += 1;
  return {
    cle: `nouvelle-${compteurNouveaux}`,
    origine: null,
    numero,
    titre: '',
    description: '',
    statut: 'facturee',
    nbJeh: null,
    prixJeh: null,
    semaineDebut: null,
    semaineFin: null,
    repartition: Object.fromEntries(
      intervenants.map((contact) => [contact, 0]),
    ),
  };
}

/** Les trois listes de l'éditeur ; `null` : liste non éditée. */
export interface Saisies {
  phases: PhaseSaisie[] | null;
  livrables: LivrableSaisi[] | null;
  elements: ElementClientSaisi[] | null;
}

/** La saisie de départ de l'éditeur. Des phases modulables partent numérotées dans leur ordre,
 *  numéros que le serveur leur donne et que les rattachements envoyés doivent désigner. */
export function saisiesInitiales(
  phases: readonly PhaseServie[] | null,
  livrables: readonly LivrableServi[] | null,
  elements: readonly ElementClientServi[] | null,
  intervenants: readonly string[],
  phasesModulables: boolean,
  prix: PrixJehCorrigeable | null = null,
): Saisies {
  const saisies: Saisies = {
    phases:
      phases === null ? null : phasesInitiales(phases, intervenants, prix),
    livrables: livrables === null ? null : livrablesInitiaux(livrables),
    elements: elements === null ? null : elementsClientInitiaux(elements),
  };
  return phasesModulables && saisies.phases !== null
    ? renumeroter(saisies.phases, saisies.livrables, saisies.elements)
    : saisies;
}

/** Les phases numérotées dans leur ordre, à partir de 1, et les rattachements suivis : un
 *  livrable ou un élément garde sa phase sous son nouveau numéro, et perd celle qui a été
 *  retirée. `null` : liste non éditée, laissée telle quelle. */
export function renumeroter(
  phases: readonly PhaseSaisie[],
  livrables: readonly LivrableSaisi[] | null,
  elements: readonly ElementClientSaisi[] | null,
): Saisies & { phases: PhaseSaisie[] } {
  const nouveaux = new Map(
    phases.map((phase, rang) => [phase.numero, rang + 1]),
  );
  return {
    phases: phases.map((phase, rang) => ({ ...phase, numero: rang + 1 })),
    livrables:
      livrables?.map((livrable) => ({
        ...livrable,
        phase:
          livrable.phase === null
            ? null
            : (nouveaux.get(livrable.phase) ?? null),
      })) ?? null,
    elements:
      elements?.map((element) => ({
        ...element,
        phases: element.phases.flatMap((numero) => nouveaux.get(numero) ?? []),
      })) ?? null,
  };
}

/** Un livrable ajouté : sans identifiant, le serveur l'attribue (MET-20). */
export function nouveauLivrable(): LivrableSaisi {
  compteurNouveaux += 1;
  return {
    cle: `nouveau-${compteurNouveaux}`,
    id: null,
    nom: '',
    format: '',
    fonctionnalites: '',
    utilisation: '',
    ressources: '',
    phase: null,
  };
}

export function elementsClientInitiaux(
  elements: readonly ElementClientServi[],
): ElementClientSaisi[] {
  return elements.map((element, rang) => ({
    cle: `servi-${rang}`,
    nom: element.nom,
    format: element.format ?? '',
    fonctionnalites: element.fonctionnalites ?? '',
    utilisation: element.utilisation ?? '',
    ressources: element.ressources ?? '',
    phases: [...element.phases],
  }));
}

export function nouvelElementClient(): ElementClientSaisi {
  compteurNouveaux += 1;
  return {
    cle: `nouveau-${compteurNouveaux}`,
    nom: '',
    format: '',
    fonctionnalites: '',
    utilisation: '',
    ressources: '',
    phases: [],
  };
}

/** Les phases cochées (valeurs de cases, en texte), dans l'ordre des phases `ordre`. */
export function phasesCochees(
  valeurs: readonly string[],
  ordre: readonly number[],
): number[] {
  const cochees = new Set(valeurs.map(Number));
  return ordre.filter((numero) => cochees.has(numero));
}

/** La liste, l'élément de rang `rang` déplacé d'un cran (`-1` : vers le haut). */
export function deplacer<T>(
  liste: readonly T[],
  rang: number,
  sens: -1 | 1,
): T[] {
  const cible = rang + sens;
  const copie = [...liste];
  if (cible < 0 || cible >= liste.length) {
    return copie;
  }
  [copie[rang], copie[cible]] = [copie[cible], copie[rang]];
  return copie;
}

/** Ce qu'il reste à répartir des JEH d'une phase, dit en une ligne ; `null` quand le compte est
 *  juste. */
export function resteDePhase(attendu: number, reparti: number): string | null {
  if (reparti < attendu) {
    return `Reste ${attendu - reparti} JEH à répartir.`;
  }
  if (reparti > attendu) {
    return `${reparti - attendu} JEH de trop.`;
  }
  return null;
}

/** Ce qu'il reste à répartir sur une phase de l'éditeur ; `null` quand elle tombe juste ou
 *  qu'il n'y a rien à départager (moins de deux intervenants). */
export function resteARepartir(
  phase: PhaseSaisie,
  intervenants: readonly string[],
): string | null {
  if (intervenants.length < 2 || phase.nbJeh === null) {
    return null;
  }
  const reparti = intervenants.reduce(
    (total, contact) => total + (phase.repartition[contact] ?? 0),
    0,
  );
  return resteDePhase(phase.nbJeh, reparti);
}

/**
 * Conseil d'une phase à 0 JEH non offerte (GEN-16) : admise — elle s'imprime « OFFERT » —, mais
 * peut-être une erreur. Le pendant, à la saisie, de `Phase.gratuite` côté serveur.
 */
export const CONSEIL_PHASE_A_ZERO =
  'Phase à 0 € : si elle est gratuite, passez-la en « Offerte ».';

export function conseilPhase(phase: PhaseSaisie): string | null {
  const aZero = phase.nbJeh === 0 || phase.prixJeh === 0;
  return aZero && phase.statut === 'facturee' ? CONSEIL_PHASE_A_ZERO : null;
}

/** Ce qui empêche d'envoyer une phase : les règles du schéma, dites avant le serveur. */
export function erreursPhase(phase: PhaseSaisie): string[] {
  const erreurs: string[] = [];
  if (phase.titre.trim() === '') {
    erreurs.push('Le titre est obligatoire.');
  }
  if (phase.nbJeh === null) {
    erreurs.push('Le nombre de JEH est un entier.');
  }
  if (
    phase.prixJeh !== null &&
    // 0 est admis : une phase gratuite (GEN-16), que `conseilPhase` propose de marquer offerte.
    (phase.prixJeh < 0 || phase.prixJeh > PRIX_JEH_MAXIMUM)
  ) {
    erreurs.push(
      `Le prix du JEH va de 0 à ${PRIX_JEH_MAXIMUM} € ; vide, c’est le prix par défaut.`,
    );
  }
  const debut = phase.semaineDebut;
  const fin = phase.semaineFin;
  if (phase.origine === null && (debut === null || fin === null)) {
    // Une phase ajoutée n'a pas de dates du document : sans semaines, elle ne serait située
    // nulle part, et le serveur la refuserait.
    erreurs.push('Donnez la semaine de début et la semaine de fin.');
  } else if ((debut === null) !== (fin === null)) {
    erreurs.push('Donnez la semaine de début et la semaine de fin, ou aucune.');
  } else if (debut !== null && fin !== null && (debut < 1 || fin < debut)) {
    erreurs.push(
      'La semaine de fin suit la semaine de début, à partir de la semaine 1.',
    );
  }
  return erreurs;
}

export function erreursLivrable(
  livrable: LivrableSaisi | ElementClientSaisi,
): string[] {
  return livrable.nom.trim() === '' ? ['Le nom est obligatoire.'] : [];
}

/**
 * Vrai pour un livrable ou un élément client rattaché à aucune des phases `numeros` (GEN-16) :
 * il n'en cite aucune, ou une que l'étude n'a pas — la règle du serveur
 * (`coherence_json.controles_rattachement_en_echec`). Sans phase, rien n'est à rattacher.
 */
export function nonRattache(
  citees: readonly number[],
  numeros: readonly number[],
): boolean {
  return (
    numeros.length > 0 &&
    (citees.length === 0 || citees.some((numero) => !numeros.includes(numero)))
  );
}

function texteOuNul(valeur: string): string | null {
  const nettoye = valeur.trim();
  return nettoye === '' ? null : nettoye;
}

/** La phase telle que le serveur l'attend : la répartition saisie, chaque intervenant cité, 0 JEH
 *  compris — le serveur refuse une répartition qui en omet un —, quand plusieurs se partagent la
 *  phase ; vide sinon — le serveur donne alors tous les JEH à l'intervenant seul (PHA-05). Avec
 *  `avecPrix` (l'aperçu d'une analyse, l'éditeur complet du Contenu), le prix du JEH saisi, `null` pour le prix par défaut. */
export function phaseCorrigee(
  phase: PhaseSaisie,
  intervenants: readonly string[],
  avecPrix = false,
): PhaseCorrigee {
  const repartition: JehIntervenant[] =
    intervenants.length < 2
      ? []
      : intervenants.map((contact) => ({
          hubspot_contact_id: contact,
          nb_jeh: phase.repartition[contact] ?? 0,
        }));
  return {
    origine: phase.origine,
    titre: phase.titre.trim(),
    description: texteOuNul(phase.description),
    offerte: phase.statut === 'offerte',
    optionnelle: phase.statut === 'optionnelle',
    // Une phase non corrigée d'une analyse incomplète garde son vide ; l'éditeur refuse celle
    // qu'on corrige sans nombre de JEH.
    nb_jeh: phase.nbJeh,
    ...(avecPrix ? { prix_jeh: phase.prixJeh } : {}),
    semaine_debut: phase.semaineDebut,
    semaine_fin: phase.semaineFin,
    intervenants: repartition,
  };
}

function livrableCorrige(livrable: LivrableSaisi): LivrableCorrige {
  return {
    id: livrable.id,
    nom: livrable.nom.trim(),
    format: texteOuNul(livrable.format),
    fonctionnalites: texteOuNul(livrable.fonctionnalites),
    utilisation: texteOuNul(livrable.utilisation),
    ressources: texteOuNul(livrable.ressources),
    phase: livrable.phase,
  };
}

function elementClientCorrige(
  element: ElementClientSaisi,
): ElementClientCorrige {
  return {
    nom: element.nom.trim(),
    format: texteOuNul(element.format),
    fonctionnalites: texteOuNul(element.fonctionnalites),
    utilisation: texteOuNul(element.utilisation),
    ressources: texteOuNul(element.ressources),
    phases: [...element.phases],
  };
}

/** Le corps renvoyé : seules les listes que l'éditeur corrige (`null` : liste non éditée) ; le
 *  prix du JEH des phases avec `avecPrix`. */
export function corrections(
  phases: readonly PhaseSaisie[] | null,
  livrables: readonly LivrableSaisi[] | null,
  intervenants: readonly string[],
  elementsClient: readonly ElementClientSaisi[] | null = null,
  avecPrix = false,
): CorrectionsEnvoyees {
  const corps: CorrectionsEnvoyees = {};
  if (phases !== null) {
    corps.phases = phases.map((phase) =>
      phaseCorrigee(phase, intervenants, avecPrix),
    );
  }
  if (livrables !== null) {
    corps.livrables = livrables.map(livrableCorrige);
  }
  if (elementsClient !== null) {
    corps.elements_client = elementsClient.map(elementClientCorrige);
  }
  return corps;
}
