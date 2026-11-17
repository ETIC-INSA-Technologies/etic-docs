/**
 * Éditeur des phases, des livrables et des éléments client — GEN-17, GEN-16, PHA-06, MET-20.
 *
 * Un même éditeur sert la fenêtre de génération (il corrige le JSON d'étude) et l'aperçu d'une
 * analyse de phasage prête (il corrige le résultat avant confirmation). Ce module en tient la
 * saisie, sans React : l'état initial tiré de ce que sert le serveur, les contrôles de forme
 * et le corps renvoyé (`CorrectionsEcriture`).
 *
 * Trois règles du serveur s'y reflètent :
 *
 *   • dans la fenêtre de génération, une phase se corrige **à sa place** : ni ajout ni retrait.
 *     L'aperçu d'une analyse en ajoute et en retire (2026-10-27) : chaque phase dit de quelle
 *     phase en place elle vient (`origine`), et les phases restent numérotées dans leur ordre,
 *     rattachements des livrables et des éléments suivis (`renumeroter`). Une phase est
 *     facturée, offerte ou optionnelle — jamais offerte et optionnelle à la fois (GEN-16) ;
 *   • la répartition de ses JEH entre les intervenants fait partie de la phase (PHA-05) : à
 *     plusieurs, chacun a sa case, et seule cette saisie part ; un intervenant seul réalise tous
 *     les JEH, que le serveur lui donne. Une somme qui ne tombe pas juste est annoncée à la
 *     génération, refusée sur une analyse ;
 *   • un livrable garde l'identifiant que le serveur a servi, **jamais affiché** : c'est lui qui
 *     fait qu'un livrable renommé ou déplacé reste celui qu'un PVFR désigne. Un livrable ajouté
 *     n'en a pas, le serveur l'attribue ;
 *   • un élément à fournir par le client est rattaché aux phases où il est nécessaire, au
 *     moins une (GEN-16). Sans phase, il s'enregistre, et la génération est refusée tant qu'il
 *     n'est pas rattaché — comme un livrable sans phase.
 */
import type {
  CorrectionsEcriture,
  ElementACorriger,
  ElementClientCorrige,
  LivrableCorrige,
  PhaseCorrigee,
} from "../types/api";
import { lireNombre } from "@etic-insa/ui";
import { PRIX_JEH_MAXIMUM, arrondiAuCentieme, prixJehValide } from "./parametres";

/** Facturée (ordinaire), offerte (comptée, à 0 €) ou optionnelle (hors des totaux). */
export type StatutPhase = "facturee" | "offerte" | "optionnelle";

export const LIBELLES_STATUT_PHASE: Record<StatutPhase, string> = {
  facturee: "Facturée",
  offerte: "Offerte",
  optionnelle: "En option",
};

/** Une intervention : un contact et ses JEH sur la phase (`IntervenantPhase`). */
type JehIntervenant = NonNullable<PhaseCorrigee["intervenants"]>[number];

/** Une phase servie à l'éditeur : celle d'une demande de la génération (`PhaseACorrigerOut`)
 *  ou celle de l'aperçu d'une analyse (une phase du JSON d'étude). */
export interface PhaseServie {
  numero: number;
  titre: string;
  description?: string | null;
  offerte?: boolean;
  optionnelle?: boolean;
  /** `null` : le document ne le dit pas (analyse incomplète) — la ligne « À compléter » le demande. */
  nb_jeh: number | null;
  /** Prix du JEH : servi par l'aperçu d'une analyse, pas par une demande de génération. */
  prix_jeh?: number | null;
  semaine_debut?: number | null;
  semaine_fin?: number | null;
  intervenants?: readonly JehIntervenant[];
}

/**
 * Le prix du JEH, quand l'éditeur le corrige (l'aperçu d'une analyse, PHA-04) : le prix par
 * défaut des paramètres et les phases qui le reçoivent — leur champ part vide. `defaut` est
 * `null` quand aucune phase ne le reçoit.
 */
export interface PrixJehCorrigeable {
  defaut: number | null;
  phases: readonly number[];
}

/** Un livrable servi à l'éditeur ; `id` absent d'un livrable qui n'en a pas encore. */
export interface LivrableServi {
  id?: string | null;
  nom: string;
  format?: string | null;
  fonctionnalites?: string | null;
  utilisation?: string | null;
  ressources?: string | null;
  phase?: number | null;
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
  nbJeh: string;
  /** Prix du JEH en euros ; `""` : le prix par défaut ; `null` : il ne se corrige pas ici
   *  (une demande de génération), et n'est pas envoyé. */
  prixJeh: string | null;
  /** Le prix au départ de la saisie : tant qu'il n'a pas changé, il n'est pas envoyé et le
   *  serveur garde le prix en place. */
  prixJehDepart: string | null;
  semaineDebut: string;
  semaineFin: string;
  /** JEH saisis par intervenant, quand il y en a plusieurs à départager. */
  repartition: Record<string, string>;
}

export interface LivrableSaisi {
  /** Clé d'affichage stable, distincte de l'identifiant : un livrable ajouté n'en a pas. */
  cle: string;
  id: string | null;
  nom: string;
  format: string;
  fonctionnalites: string;
  utilisation: string;
  ressources: string;
  /** Numéro de la phase de rattachement, `""` : aucune. */
  phase: string;
}

/** Un élément à fournir par le client servi à l'éditeur. */
export interface ElementClientServi {
  nom: string;
  format?: string | null;
  fonctionnalites?: string | null;
  utilisation?: string | null;
  ressources?: string | null;
  phases?: readonly number[];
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

function texte(valeur: string | null | undefined): string {
  return valeur ?? "";
}

function nombre(valeur: number | null | undefined): string {
  return valeur === null || valeur === undefined ? "" : String(valeur);
}

/** Un nombre saisi : `""` → `null` ; sinon l'entier positif ou nul, ou `NaN` s'il est
 *  illisible. Seule lecture d'une case de JEH, ici comme dans la saisie de la répartition. */
export function entierSaisi(valeur: string): number | null {
  const nettoye = valeur.trim();
  if (nettoye === "") return null;
  const entier = Number(nettoye);
  return Number.isInteger(entier) && entier >= 0 ? entier : Number.NaN;
}

/** JEH répartis entre plusieurs cases — une case vide compte 0 —, ou `null` si l'une est
 *  illisible. */
export function sommeJeh(cases: readonly string[]): number | null {
  let total = 0;
  for (const valeur of cases) {
    const jeh = entierSaisi(valeur);
    if (jeh !== null && Number.isNaN(jeh)) return null;
    total += jeh ?? 0;
  }
  return total;
}

function statutDe(phase: PhaseServie): StatutPhase {
  if (phase.offerte) return "offerte";
  return phase.optionnelle ? "optionnelle" : "facturee";
}

/** Le prix servi d'une phase, `""` quand c'est le prix par défaut (le champ part vide),
 *  `null` quand le prix ne se corrige pas. */
function prixInitial(phase: PhaseServie, prix: PrixJehCorrigeable | null): string | null {
  if (prix === null) return null;
  return prix.phases.includes(phase.numero) ? "" : nombre(phase.prix_jeh);
}

export function phasesInitiales(
  phases: readonly PhaseServie[],
  intervenants: readonly string[],
  prix: PrixJehCorrigeable | null = null,
): PhaseSaisie[] {
  return phases.map((phase) => {
    const servis = phase.intervenants ?? [];
    const repartition: Record<string, string> = {};
    for (const contact of intervenants) {
      const jeh = servis.find((entree) => entree.hubspot_contact_id === contact)?.nb_jeh ?? 0;
      repartition[contact] = jeh ? String(jeh) : "";
    }
    const prixJeh = prixInitial(phase, prix);
    return {
      cle: `servie-${phase.numero}`,
      origine: phase.numero,
      numero: phase.numero,
      titre: phase.titre,
      description: texte(phase.description),
      statut: statutDe(phase),
      nbJeh: nombre(phase.nb_jeh),
      prixJeh,
      prixJehDepart: prixJeh,
      semaineDebut: nombre(phase.semaine_debut),
      semaineFin: nombre(phase.semaine_fin),
      repartition,
    };
  });
}

let compteurNouveaux = 0;

/** Une phase ajoutée, en dernier : facturée, sans origine — le serveur la crée. */
export function nouvellePhase(
  numero: number,
  intervenants: readonly string[],
  prix: PrixJehCorrigeable | null = null,
): PhaseSaisie {
  compteurNouveaux += 1;
  return {
    cle: `nouvelle-${compteurNouveaux}`,
    origine: null,
    numero,
    titre: "",
    description: "",
    statut: "facturee",
    nbJeh: "",
    prixJeh: prix === null ? null : "",
    prixJehDepart: prix === null ? null : "",
    semaineDebut: "",
    semaineFin: "",
    repartition: Object.fromEntries(intervenants.map((contact) => [contact, ""])),
  };
}

/** L'élément qu'une ligne « À compléter » ou le bouton d'une incohérence ouvre, et lui seul :
 *  `rang` (à partir de 0) désigne sa position dans sa liste, `null` la liste entière. */
export interface CibleCorrection {
  type: "phase" | "livrable" | "element_client";
  rang: number | null;
}

/**
 * Ce que le bouton d'une incohérence ouvre (« Rattacher aux phases », « Corriger la
 * répartition des JEH »), comme sur la carte : un seul élément, lui seul ; plusieurs d'une même
 * liste, ou la liste entière, cette liste ; des listes différentes, l'éditeur entier
 * (`undefined`).
 */
export function cibleReparation(
  elements: readonly ElementACorriger[],
): CibleCorrection | undefined {
  const [premier] = elements;
  if (premier === undefined || elements.some((element) => element.type !== premier.type)) {
    return undefined;
  }
  return { type: premier.type, rang: elements.length === 1 ? premier.rang : null };
}

/** Les trois listes de l'éditeur ; `null` : liste non éditée. */
export interface Saisies {
  phases: PhaseSaisie[] | null;
  livrables: LivrableSaisi[] | null;
  elements: ElementClientSaisi[] | null;
}

/** La saisie de départ de l'éditeur. Des phases modulables partent
 *  numérotées dans leur ordre, numéros que le serveur leur donne et que les rattachements
 *  envoyés doivent désigner. */
export function saisiesInitiales(
  phases: readonly PhaseServie[] | null,
  livrables: readonly LivrableServi[] | null,
  elements: readonly ElementClientServi[] | null,
  intervenants: readonly string[],
  phasesModulables: boolean,
  prix: PrixJehCorrigeable | null = null,
): Saisies {
  const saisies: Saisies = {
    phases: phases === null ? null : phasesInitiales(phases, intervenants, prix),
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
  const nouveaux = new Map(phases.map((phase, rang) => [phase.numero, rang + 1]));
  return {
    phases: phases.map((phase, rang) => ({ ...phase, numero: rang + 1 })),
    livrables:
      livrables?.map((livrable) => {
        const numero = livrable.phase === "" ? undefined : nouveaux.get(Number(livrable.phase));
        return { ...livrable, phase: numero === undefined ? "" : String(numero) };
      }) ?? null,
    elements:
      elements?.map((element) => ({
        ...element,
        phases: element.phases.flatMap((numero) => nouveaux.get(numero) ?? []),
      })) ?? null,
  };
}

export function livrablesInitiaux(livrables: readonly LivrableServi[]): LivrableSaisi[] {
  return livrables.map((livrable, rang) => ({
    cle: livrable.id ?? `servi-${rang}`,
    id: livrable.id ?? null,
    nom: livrable.nom,
    format: texte(livrable.format),
    fonctionnalites: texte(livrable.fonctionnalites),
    utilisation: texte(livrable.utilisation),
    ressources: texte(livrable.ressources),
    phase: nombre(livrable.phase),
  }));
}

/** Un livrable ajouté : sans identifiant, le serveur l'attribue (MET-20). */
export function nouveauLivrable(): LivrableSaisi {
  compteurNouveaux += 1;
  return {
    cle: `nouveau-${compteurNouveaux}`,
    id: null,
    nom: "",
    format: "",
    fonctionnalites: "",
    utilisation: "",
    ressources: "",
    phase: "",
  };
}

export function elementsClientInitiaux(
  elements: readonly ElementClientServi[],
): ElementClientSaisi[] {
  return elements.map((element, rang) => ({
    cle: `servi-${rang}`,
    nom: element.nom,
    format: texte(element.format),
    fonctionnalites: texte(element.fonctionnalites),
    utilisation: texte(element.utilisation),
    ressources: texte(element.ressources),
    phases: [...(element.phases ?? [])],
  }));
}

export function nouvelElementClient(): ElementClientSaisi {
  compteurNouveaux += 1;
  return {
    cle: `nouveau-${compteurNouveaux}`,
    nom: "",
    format: "",
    fonctionnalites: "",
    utilisation: "",
    ressources: "",
    phases: [],
  };
}

/** Les phases d'un élément, celle de `numero` cochée ou décochée, dans l'ordre de `ordre`. */
export function basculerPhase(
  phases: readonly number[],
  numero: number,
  ordre: readonly number[],
): number[] {
  const cochees = new Set(phases);
  if (cochees.has(numero)) cochees.delete(numero);
  else cochees.add(numero);
  return ordre.filter((candidat) => cochees.has(candidat));
}

/** La liste, l'élément de rang `rang` déplacé d'un cran (`-1` : vers le haut). */
export function deplacer<T>(liste: readonly T[], rang: number, sens: -1 | 1): T[] {
  const cible = rang + sens;
  if (cible < 0 || cible >= liste.length) return [...liste];
  const copie = [...liste];
  [copie[rang], copie[cible]] = [copie[cible], copie[rang]];
  return copie;
}

/** Ce qu'il reste à répartir sur une phase, dit en une ligne ; `null` quand elle tombe juste
 *  ou qu'il n'y a rien à départager (moins de deux intervenants). */
export function resteARepartir(phase: PhaseSaisie, intervenants: readonly string[]): string | null {
  if (intervenants.length < 2) return null;
  const attendu = entierSaisi(phase.nbJeh);
  const reparti = sommeJeh(intervenants.map((contact) => phase.repartition[contact] ?? ""));
  if (attendu === null || Number.isNaN(attendu) || reparti === null) return null;
  if (reparti < attendu) return `Reste ${attendu - reparti} JEH à répartir.`;
  if (reparti > attendu) return `${reparti - attendu} JEH de trop.`;
  return null;
}

/** Un prix saisi : vide ou non corrigeable → `null` (le prix par défaut) ; sinon le nombre,
 *  `NaN` s'il est illisible. */
function prixSaisi(valeur: string | null): number | null {
  if (valeur === null || valeur.trim() === "") return null;
  return lireNombre(valeur) ?? Number.NaN;
}

/** Conseil d'une phase facturée à 0 — 0 JEH ou un prix du JEH nul (GEN-16) : admise — elle
 *  s'imprime « OFFERT » —, mais peut-être une erreur. Le pendant, à la saisie, de
 *  `Phase.gratuite` côté serveur. */
export const CONSEIL_PHASE_A_ZERO = "Phase à 0 € : si elle est gratuite, passez-la en « Offerte ».";

export function conseilPhase(phase: PhaseSaisie): string | null {
  const aZero = entierSaisi(phase.nbJeh) === 0 || prixSaisi(phase.prixJeh) === 0;
  return aZero && phase.statut === "facturee" ? CONSEIL_PHASE_A_ZERO : null;
}

/** Ce qui empêche d'envoyer une phase — les règles du schéma, dites avant le serveur. */
export function erreursPhase(phase: PhaseSaisie): string[] {
  const erreurs: string[] = [];
  if (phase.titre.trim() === "") erreurs.push("Le titre est obligatoire.");
  const jeh = entierSaisi(phase.nbJeh);
  if (jeh === null || Number.isNaN(jeh)) erreurs.push("Le nombre de JEH est un entier.");
  const prix = prixSaisi(phase.prixJeh);
  // 0 est admis : une phase gratuite (GEN-16), que `conseilPhase` propose de marquer offerte.
  if (prix !== null && prix !== 0 && !prixJehValide(prix)) {
    erreurs.push(
      `Le prix du JEH va de 0 à ${PRIX_JEH_MAXIMUM} € ; vide, c'est le prix par défaut.`,
    );
  }
  const debut = entierSaisi(phase.semaineDebut);
  const fin = entierSaisi(phase.semaineFin);
  if ((debut !== null && Number.isNaN(debut)) || (fin !== null && Number.isNaN(fin))) {
    erreurs.push("Les semaines sont des entiers.");
  } else if (phase.origine === null && (debut === null || fin === null)) {
    // Une phase ajoutée n'a pas de dates du document : sans semaines, elle ne serait située
    // nulle part, et le serveur la refuserait.
    erreurs.push("Donnez la semaine de début et la semaine de fin.");
  } else if ((debut === null) !== (fin === null)) {
    erreurs.push("Donnez la semaine de début et la semaine de fin, ou aucune.");
  } else if (debut !== null && fin !== null && (debut < 1 || fin < debut)) {
    erreurs.push("La semaine de fin suit la semaine de début, à partir de la semaine 1.");
  }
  return erreurs;
}

export function erreursLivrable(livrable: LivrableSaisi | ElementClientSaisi): string[] {
  return livrable.nom.trim() === "" ? ["Le nom est obligatoire."] : [];
}

/** Le prix envoyé, au centime ; `null` : le prix par défaut des paramètres. */
function prixCorrige(valeur: string | null): number | null {
  const prix = prixSaisi(valeur);
  return prix === null || Number.isNaN(prix) ? null : arrondiAuCentieme(prix);
}

/** La phase telle que le serveur l'attend : la répartition saisie, chaque intervenant cité,
 *  0 JEH compris — le serveur refuse une répartition qui en omet un —, quand plusieurs
 *  intervenants se partagent la phase ; vide sinon — le serveur donne alors tous les JEH à
 *  l'intervenant seul (PHA-05). */
export function phaseCorrigee(phase: PhaseSaisie, intervenants: readonly string[]): PhaseCorrigee {
  const repartition: JehIntervenant[] =
    intervenants.length < 2
      ? []
      : intervenants.map((contact) => ({
          hubspot_contact_id: contact,
          nb_jeh: entierSaisi(phase.repartition[contact] ?? "") ?? 0,
        }));
  return {
    origine: phase.origine,
    titre: phase.titre.trim(),
    description: phase.description.trim() || null,
    offerte: phase.statut === "offerte",
    optionnelle: phase.statut === "optionnelle",
    // Vide : le JEH d'une phase que la correction ne touche pas reste inconnu (`null`), et non 0.
    nb_jeh: entierSaisi(phase.nbJeh),
    // Un prix inchangé n'est pas envoyé : omis, le serveur garde le prix en place ; `null`
    // (champ vidé) demande le prix par défaut des paramètres.
    ...(phase.prixJeh === null || phase.prixJeh.trim() === phase.prixJehDepart
      ? {}
      : { prix_jeh: prixCorrige(phase.prixJeh) }),
    semaine_debut: entierSaisi(phase.semaineDebut),
    semaine_fin: entierSaisi(phase.semaineFin),
    intervenants: repartition,
  };
}

export function livrableCorrige(livrable: LivrableSaisi): LivrableCorrige {
  const phase = entierSaisi(livrable.phase);
  return {
    id: livrable.id,
    nom: livrable.nom.trim(),
    format: livrable.format.trim() || null,
    fonctionnalites: livrable.fonctionnalites.trim() || null,
    utilisation: livrable.utilisation.trim() || null,
    ressources: livrable.ressources.trim() || null,
    phase: phase === null || Number.isNaN(phase) ? null : phase,
  };
}

export function elementClientCorrige(element: ElementClientSaisi): ElementClientCorrige {
  return {
    nom: element.nom.trim(),
    format: element.format.trim() || null,
    fonctionnalites: element.fonctionnalites.trim() || null,
    utilisation: element.utilisation.trim() || null,
    ressources: element.ressources.trim() || null,
    phases: [...element.phases],
  };
}

/** Le corps renvoyé : seules les listes que l'éditeur corrige (`null` : liste non éditée). */
export function corrections(
  phases: readonly PhaseSaisie[] | null,
  livrables: readonly LivrableSaisi[] | null,
  intervenants: readonly string[],
  elementsClient: readonly ElementClientSaisi[] | null = null,
): CorrectionsEcriture {
  const corps: CorrectionsEcriture = {};
  if (phases !== null) corps.phases = phases.map((phase) => phaseCorrigee(phase, intervenants));
  if (livrables !== null) corps.livrables = livrables.map(livrableCorrige);
  if (elementsClient !== null) corps.elements_client = elementsClient.map(elementClientCorrige);
  return corps;
}
