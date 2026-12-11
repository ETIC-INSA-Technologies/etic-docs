/**
 * Modèle de l'éditeur des phases, des livrables et des éléments client — GEN-17, GEN-16, PHA-06,
 * MET-20 —, **commun à la carte et à l'admin** : l'admin l'importe par son chemin
 * (`frontend/src/lib/corrections.ts`). TypeScript pur : aucun import, ni React, ni `@hubspot/*`,
 * ni `@etic-insa/*` (règle ESLint de `commun/`).
 *
 * Chaque client lit ses champs de nombres à sa façon — des nombres sur la carte (`NumberInput`),
 * du texte dans l'admin (`<input>`) : `modeleCorrections` reçoit cette lecture (`Lecture`) et
 * rend les fonctions de la saisie ; chaque client en tient l'instance dans son adaptateur
 * (`corrections.ts` de la carte, `lib/corrections.ts` de l'admin).
 *
 * Un même éditeur sert la fenêtre de génération, qui corrige le JSON d'étude, l'aperçu d'une
 * analyse de phasage prête, qui corrige son résultat avant confirmation, et l'éditeur complet du
 * Contenu. Les règles sont celles du serveur :
 *
 * - dans la fenêtre de génération, une phase se corrige **à sa place** (ni ajout ni retrait).
 *   L'aperçu d'une analyse et le Contenu en ajoutent et en retirent : chaque phase dit de quelle
 *   phase en place elle vient (`origine`), et les phases restent numérotées dans leur ordre,
 *   rattachements suivis (`renumeroter`). Une phase est facturée, offerte ou en option, jamais
 *   offerte et optionnelle à la fois (GEN-16). Une phase offerte est à 0 JEH : ni JEH, ni prix,
 *   ni répartition ne s'y saisissent ; une autre compte au moins 1 JEH, à un prix non nul ;
 * - sur l'aperçu d'une analyse et dans le Contenu, le prix du JEH d'une phase se corrige
 *   (PHA-04) : vide, c'est le prix par défaut des paramètres ; inchangé, il n'est pas envoyé et
 *   la phase garde le sien ;
 * - la répartition de ses JEH fait partie de la phase (PHA-05) : à plusieurs, chacun a sa case,
 *   et seule cette saisie part ; un intervenant seul réalise tous les JEH, que le serveur lui
 *   donne. Une somme qui ne tombe pas juste est annoncée à la génération, refusée sur une
 *   analyse ;
 * - un livrable garde l'identifiant que le serveur a servi, **jamais affiché** : c'est lui qui
 *   fait qu'un livrable renommé ou déplacé reste celui qu'un PVFR désigne. Un livrable ajouté
 *   n'en a pas, le serveur l'attribue (MET-20) ;
 * - un livrable est rattaché à la phase qui le produit, un élément à fournir par le client aux
 *   phases où il est nécessaire, au moins une (GEN-16). Sans phase, ils s'enregistrent, et la
 *   génération est refusée tant qu'ils ne sont pas rattachés (`nonRattache`).
 */

/** Facturée (ordinaire), offerte (à 0 JEH) ou optionnelle (hors des totaux). */
export type StatutPhase = 'facturee' | 'offerte' | 'optionnelle';

export const LIBELLES_STATUT_PHASE: Record<StatutPhase, string> = {
  facturee: 'Facturée',
  offerte: 'Offerte',
  optionnelle: 'En option',
};

/** Copie de `PRIX_JEH_MAXIMUM` (`backend/app/core/constants.py`) : au-delà, le serveur refuse. */
export const PRIX_JEH_MAXIMUM = 5000;

/** Une intervention : un contact et ses JEH sur la phase (`IntervenantPhase`). */
export interface JehIntervenant {
  hubspot_contact_id: string;
  nb_jeh: number;
}

/** Une phase servie : celle d'une demande de génération, ou celle de l'aperçu d'une analyse. */
export interface PhaseServie {
  numero: number;
  titre: string;
  description?: string | null;
  offerte?: boolean;
  optionnelle?: boolean;
  /** `null` : le document ne le dit pas (résultat d'une analyse incomplète, PHA-10). */
  nb_jeh: number | null;
  /** Prix du JEH : servi par l'aperçu d'une analyse, pas par une demande de génération. */
  prix_jeh?: number | null;
  semaine_debut?: number | null;
  semaine_fin?: number | null;
  intervenants?: readonly JehIntervenant[];
}

/**
 * Le prix du JEH, quand l'éditeur le corrige (l'aperçu d'une analyse, le Contenu, PHA-04) : le
 * prix par défaut des paramètres et les phases qui le reçoivent — leur champ part vide.
 * `defaut` est `null` quand aucune phase ne le reçoit : le serveur ne le sert qu'avec son
 * avertissement.
 */
export interface PrixJehCorrigeable {
  defaut: number | null;
  phases: readonly number[];
}

/** Un livrable servi ; l'aperçu d'une analyse n'en sert pas l'identifiant. */
export interface LivrableServi {
  id?: string | null;
  nom: string;
  format?: string | null;
  fonctionnalites?: string | null;
  utilisation?: string | null;
  ressources?: string | null;
  /** Ce qui n'est pas assuré pour ce livrable, une limite par ligne. */
  limites?: string | null;
  phase?: number | null;
}

/** Un élément à fournir par le client servi (GEN-16). */
export interface ElementClientServi {
  nom: string;
  format?: string | null;
  fonctionnalites?: string | null;
  utilisation?: string | null;
  ressources?: string | null;
  phases?: readonly number[];
}

/**
 * Une phase saisie ; `N` : la représentation d'un champ de nombre dans le client (`number |
 * null` sur la carte, `string` dans l'admin).
 */
export interface PhaseSaisie<N> {
  /** Clé d'affichage stable : le numéro change quand une phase est retirée avant elle. */
  cle: string;
  /** Numéro de la phase servie qu'elle corrige ; `null` : phase ajoutée. */
  origine: number | null;
  numero: number;
  titre: string;
  description: string;
  statut: StatutPhase;
  /** Vide : champ vidé, à remplir avant l'envoi. */
  nbJeh: N;
  /** Prix du JEH saisi ; vide : le prix par défaut. Envoyé seulement s'il se corrige. */
  prixJeh: N;
  /** Le prix au départ de la saisie : tant qu'il n'a pas changé, il n'est pas envoyé et le
   *  serveur garde le prix en place. */
  prixJehDepart: N;
  semaineDebut: N;
  semaineFin: N;
  /** JEH par intervenant, quand plusieurs se partagent la phase. */
  repartition: Record<string, N>;
}

export interface LivrableSaisi<N> {
  /** Clé d'affichage stable : un livrable ajouté n'a pas d'identifiant. */
  cle: string;
  id: string | null;
  nom: string;
  format: string;
  fonctionnalites: string;
  utilisation: string;
  ressources: string;
  /** Une limite par ligne ; vide : aucune. */
  limites: string;
  /** Numéro de la phase de rattachement ; vide : aucune. */
  phase: N;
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

/** Les trois listes de l'éditeur ; `null` : liste non éditée. */
export interface Saisies<N> {
  phases: PhaseSaisie<N>[] | null;
  livrables: LivrableSaisi<N>[] | null;
  elements: ElementClientSaisi[] | null;
}

/** Une phase corrigée, à sa place (`PhaseCorrigeeIn`, GEN-17) — ou, sur l'aperçu d'une analyse
 *  et dans le Contenu, à sa nouvelle place : `origine` désigne la phase en place qu'elle
 *  corrige, `null` une phase ajoutée. */
export interface PhaseCorrigee {
  origine: number | null;
  titre: string;
  description: string | null;
  offerte: boolean;
  optionnelle: boolean;
  /** `null` : phase d'une analyse incomplète laissée sans nombre de JEH (PHA-10). */
  nb_jeh: number | null;
  /** Prix du JEH, sur l'aperçu d'une analyse et dans le Contenu (PHA-04) : `null`, le prix par
   *  défaut des paramètres ; omis, le prix en place. La fenêtre de génération ne l'envoie pas. */
  prix_jeh?: number | null;
  semaine_debut: number | null;
  semaine_fin: number | null;
  intervenants: JehIntervenant[];
}

/** Un livrable corrigé (`LivrableCorrigeIn`) : `id` nul pour un livrable ajouté (MET-20). */
export interface LivrableCorrige {
  id: string | null;
  nom: string;
  format: string | null;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  limites: string | null;
  phase: number | null;
}

/** Un élément à fournir par le client corrigé (`ElementClientCorrigeIn`), avec ses phases
 *  (GEN-16). */
export interface ElementClientCorrige {
  nom: string;
  format: string | null;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  phases: number[];
}

/** Ce que l'éditeur renvoie (`CorrectionsIn`) : seules les listes qu'il corrige. */
export interface CorrectionsEnvoyees {
  phases?: PhaseCorrigee[];
  livrables?: LivrableCorrige[];
  elements_client?: ElementClientCorrige[];
}

/**
 * La lecture des champs de nombres d'un client. `entier` et `montant` rendent `null` pour un
 * champ vide et `NaN` pour une saisie illisible.
 */
export interface Lecture<N> {
  /** Un champ vide. */
  vide: N;
  /** Une case de répartition à 0 JEH. */
  zero: N;
  /** Un nombre servi, tel que le champ le montre ; `null` : vide. */
  ecrire(valeur: number | null | undefined): N;
  /** Un entier positif ou nul. */
  entier(valeur: N): number | null;
  /** Un montant en euros, au centime. */
  montant(valeur: N): number | null;
}

let compteurNouveaux = 0;

function cleNouvelle(prefixe: string): string {
  compteurNouveaux += 1;
  return `${prefixe}-${compteurNouveaux}`;
}

function texteOuNul(valeur: string): string | null {
  const nettoye = valeur.trim();
  return nettoye === '' ? null : nettoye;
}

function statutDe(phase: PhaseServie): StatutPhase {
  if (phase.offerte) {
    return 'offerte';
  }
  return phase.optionnelle ? 'optionnelle' : 'facturee';
}

/** Un nombre lu, `null` s'il est vide ou illisible. */
function lisible(valeur: number | null): number | null {
  return valeur === null || Number.isNaN(valeur) ? null : valeur;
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
    phases: [...(element.phases ?? [])],
  }));
}

export function nouvelElementClient(): ElementClientSaisi {
  return {
    cle: cleNouvelle('nouveau'),
    nom: '',
    format: '',
    fonctionnalites: '',
    utilisation: '',
    ressources: '',
    phases: [],
  };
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

export function erreursLivrable(livrable: { nom: string }): string[] {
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

/** Les fonctions de la saisie pour un client qui lit ses nombres par `lecture`. */
export function modeleCorrections<N>(lecture: Lecture<N>) {
  /** Le prix servi d'une phase ; vide quand c'est le prix par défaut, ou qu'il ne se corrige
   *  pas. */
  function prixInitial(phase: PhaseServie, prix: PrixJehCorrigeable | null): N {
    if (prix === null || prix.phases.includes(phase.numero)) {
      return lecture.vide;
    }
    return lecture.ecrire(phase.prix_jeh);
  }

  function phasesInitiales(
    phases: readonly PhaseServie[],
    intervenants: readonly string[],
    prix: PrixJehCorrigeable | null = null,
  ): PhaseSaisie<N>[] {
    return phases.map((phase) => {
      const repartition: Record<string, N> = {};
      for (const contact of intervenants) {
        const jeh = phase.intervenants?.find(
          (entree) => entree.hubspot_contact_id === contact,
        )?.nb_jeh;
        repartition[contact] = jeh ? lecture.ecrire(jeh) : lecture.zero;
      }
      const prixJeh = prixInitial(phase, prix);
      return {
        cle: `servie-${phase.numero}`,
        origine: phase.numero,
        numero: phase.numero,
        titre: phase.titre,
        description: phase.description ?? '',
        statut: statutDe(phase),
        nbJeh: lecture.ecrire(phase.nb_jeh),
        prixJeh,
        prixJehDepart: prixJeh,
        semaineDebut: lecture.ecrire(phase.semaine_debut),
        semaineFin: lecture.ecrire(phase.semaine_fin),
        repartition,
      };
    });
  }

  /** Une phase ajoutée, en dernier : facturée, sans origine — le serveur la crée. */
  function nouvellePhase(
    numero: number,
    intervenants: readonly string[],
  ): PhaseSaisie<N> {
    return {
      cle: cleNouvelle('nouvelle'),
      origine: null,
      numero,
      titre: '',
      description: '',
      statut: 'facturee',
      nbJeh: lecture.vide,
      prixJeh: lecture.vide,
      prixJehDepart: lecture.vide,
      semaineDebut: lecture.vide,
      semaineFin: lecture.vide,
      repartition: Object.fromEntries(
        intervenants.map((contact) => [contact, lecture.zero]),
      ),
    };
  }

  function livrablesInitiaux(
    livrables: readonly LivrableServi[],
  ): LivrableSaisi<N>[] {
    return livrables.map((livrable, rang) => ({
      cle: livrable.id ?? `servi-${rang}`,
      id: livrable.id ?? null,
      nom: livrable.nom,
      format: livrable.format ?? '',
      fonctionnalites: livrable.fonctionnalites ?? '',
      utilisation: livrable.utilisation ?? '',
      ressources: livrable.ressources ?? '',
      limites: livrable.limites ?? '',
      phase: lecture.ecrire(livrable.phase),
    }));
  }

  /** Un livrable ajouté : sans identifiant, le serveur l'attribue (MET-20). */
  function nouveauLivrable(): LivrableSaisi<N> {
    return {
      cle: cleNouvelle('nouveau'),
      id: null,
      nom: '',
      format: '',
      fonctionnalites: '',
      utilisation: '',
      ressources: '',
      limites: '',
      phase: lecture.vide,
    };
  }

  /** Le numéro de la phase d'un livrable ; `null` : aucune. */
  function phaseDuLivrable(livrable: LivrableSaisi<N>): number | null {
    return lisible(lecture.entier(livrable.phase));
  }

  /** Les phases numérotées dans leur ordre, à partir de 1, et les rattachements suivis : un
   *  livrable ou un élément garde sa phase sous son nouveau numéro, et perd celle qui a été
   *  retirée. `null` : liste non éditée, laissée telle quelle. */
  function renumeroter(
    phases: readonly PhaseSaisie<N>[],
    livrables: readonly LivrableSaisi<N>[] | null,
    elements: readonly ElementClientSaisi[] | null,
  ): Saisies<N> & { phases: PhaseSaisie<N>[] } {
    const nouveaux = new Map(
      phases.map((phase, rang) => [phase.numero, rang + 1]),
    );
    return {
      phases: phases.map((phase, rang) => ({ ...phase, numero: rang + 1 })),
      livrables:
        livrables?.map((livrable) => {
          const avant = phaseDuLivrable(livrable);
          const numero = avant === null ? undefined : nouveaux.get(avant);
          return {
            ...livrable,
            phase: numero === undefined ? lecture.vide : lecture.ecrire(numero),
          };
        }) ?? null,
      elements:
        elements?.map((element) => ({
          ...element,
          phases: element.phases.flatMap(
            (numero) => nouveaux.get(numero) ?? [],
          ),
        })) ?? null,
    };
  }

  /** La saisie de départ de l'éditeur. Des phases modulables partent numérotées dans leur
   *  ordre, numéros que le serveur leur donne et que les rattachements envoyés doivent
   *  désigner. */
  function saisiesInitiales(
    phases: readonly PhaseServie[] | null,
    livrables: readonly LivrableServi[] | null,
    elements: readonly ElementClientServi[] | null,
    intervenants: readonly string[],
    phasesModulables: boolean,
    prix: PrixJehCorrigeable | null = null,
  ): Saisies<N> {
    const saisies: Saisies<N> = {
      phases:
        phases === null ? null : phasesInitiales(phases, intervenants, prix),
      livrables: livrables === null ? null : livrablesInitiaux(livrables),
      elements: elements === null ? null : elementsClientInitiaux(elements),
    };
    return phasesModulables && saisies.phases !== null
      ? renumeroter(saisies.phases, saisies.livrables, saisies.elements)
      : saisies;
  }

  /** Les JEH répartis sur une phase — une case vide compte 0 —, `null` si l'une est
   *  illisible. */
  function reparti(
    phase: PhaseSaisie<N>,
    intervenants: readonly string[],
  ): number | null {
    let total = 0;
    for (const contact of intervenants) {
      const jeh = lecture.entier(phase.repartition[contact] ?? lecture.zero);
      if (jeh !== null && Number.isNaN(jeh)) {
        return null;
      }
      total += jeh ?? 0;
    }
    return total;
  }

  /** Ce qu'il reste à répartir sur une phase de l'éditeur ; `null` quand elle tombe juste, que
   *  la saisie est illisible ou qu'il n'y a rien à départager (moins de deux intervenants, ou
   *  une phase offerte). */
  function resteARepartir(
    phase: PhaseSaisie<N>,
    intervenants: readonly string[],
  ): string | null {
    if (intervenants.length < 2 || phase.statut === 'offerte') {
      return null;
    }
    const attendu = lisible(lecture.entier(phase.nbJeh));
    const total = reparti(phase, intervenants);
    return attendu === null || total === null
      ? null
      : resteDePhase(attendu, total);
  }

  /** Ce qui empêche d'envoyer une phase : les règles du schéma, dites avant le serveur. Une
   *  phase à 0 JEH ou à un prix nul serait offerte (GEN-16) : c'est son statut qui le dit. */
  function erreursPhase(phase: PhaseSaisie<N>): string[] {
    const erreurs: string[] = [];
    if (phase.titre.trim() === '') {
      erreurs.push('Le titre est obligatoire.');
    }
    if (phase.statut !== 'offerte') {
      const jeh = lisible(lecture.entier(phase.nbJeh));
      if (jeh === null || jeh < 1) {
        erreurs.push(
          'Le nombre de JEH est un entier d’au moins 1 ; une phase gratuite est « Offerte ».',
        );
      }
      const prix = lecture.montant(phase.prixJeh);
      if (
        prix !== null &&
        (Number.isNaN(prix) || prix <= 0 || prix > PRIX_JEH_MAXIMUM)
      ) {
        erreurs.push(
          `Le prix du JEH va jusqu’à ${PRIX_JEH_MAXIMUM} €, sans être nul ; vide, c’est le prix par défaut.`,
        );
      }
    }
    const debut = lecture.entier(phase.semaineDebut);
    const fin = lecture.entier(phase.semaineFin);
    if (
      (debut !== null && Number.isNaN(debut)) ||
      (fin !== null && Number.isNaN(fin))
    ) {
      erreurs.push('Les semaines sont des entiers.');
    } else if (phase.origine === null && (debut === null || fin === null)) {
      // Une phase ajoutée n'a pas de dates du document : sans semaines, elle ne serait située
      // nulle part, et le serveur la refuserait.
      erreurs.push('Donnez la semaine de début et la semaine de fin.');
    } else if ((debut === null) !== (fin === null)) {
      erreurs.push(
        'Donnez la semaine de début et la semaine de fin, ou aucune.',
      );
    } else if (debut !== null && fin !== null && (debut < 1 || fin < debut)) {
      erreurs.push(
        'La semaine de fin suit la semaine de début, à partir de la semaine 1.',
      );
    }
    return erreurs;
  }

  /**
   * La phase telle que le serveur l'attend : la répartition saisie, chaque intervenant cité,
   * 0 JEH compris — le serveur refuse une répartition qui en omet un —, quand plusieurs se
   * partagent la phase ; vide sinon — le serveur donne alors tous les JEH à l'intervenant seul
   * (PHA-05). Avec `avecPrix` (l'aperçu d'une analyse, le Contenu), le prix du JEH s'il a
   * changé : omis, le serveur garde le prix en place ; `null` (champ vidé), le prix par défaut.
   * Une phase offerte part à 0 JEH, sans répartition ni prix.
   */
  function phaseCorrigee(
    phase: PhaseSaisie<N>,
    intervenants: readonly string[],
    avecPrix = false,
  ): PhaseCorrigee {
    const offerte = phase.statut === 'offerte';
    const repartition: JehIntervenant[] =
      intervenants.length < 2 || offerte
        ? []
        : intervenants.map((contact) => ({
            hubspot_contact_id: contact,
            nb_jeh:
              lisible(
                lecture.entier(phase.repartition[contact] ?? lecture.zero),
              ) ?? 0,
          }));
    const prix = lisible(lecture.montant(phase.prixJeh));
    const prixChange = prix !== lisible(lecture.montant(phase.prixJehDepart));
    return {
      origine: phase.origine,
      titre: phase.titre.trim(),
      description: texteOuNul(phase.description),
      offerte,
      optionnelle: phase.statut === 'optionnelle',
      // Vide : une phase non corrigée d'une analyse incomplète garde son JEH inconnu (`null`),
      // et non 0 ; l'éditeur refuse celle qu'on corrige sans nombre de JEH.
      nb_jeh: offerte ? 0 : lisible(lecture.entier(phase.nbJeh)),
      ...(avecPrix && prixChange && !offerte ? { prix_jeh: prix } : {}),
      semaine_debut: lisible(lecture.entier(phase.semaineDebut)),
      semaine_fin: lisible(lecture.entier(phase.semaineFin)),
      intervenants: repartition,
    };
  }

  function livrableCorrige(livrable: LivrableSaisi<N>): LivrableCorrige {
    return {
      id: livrable.id,
      nom: livrable.nom.trim(),
      format: texteOuNul(livrable.format),
      fonctionnalites: texteOuNul(livrable.fonctionnalites),
      utilisation: texteOuNul(livrable.utilisation),
      ressources: texteOuNul(livrable.ressources),
      limites: texteOuNul(livrable.limites),
      phase: phaseDuLivrable(livrable),
    };
  }

  /** Le corps renvoyé : seules les listes que l'éditeur corrige (`null` : liste non éditée) ;
   *  le prix du JEH des phases avec `avecPrix`. */
  function corrections(
    phases: readonly PhaseSaisie<N>[] | null,
    livrables: readonly LivrableSaisi<N>[] | null,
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

  return {
    phasesInitiales,
    nouvellePhase,
    livrablesInitiaux,
    nouveauLivrable,
    phaseDuLivrable,
    renumeroter,
    saisiesInitiales,
    resteARepartir,
    erreursPhase,
    phaseCorrigee,
    livrableCorrige,
    corrections,
  };
}
