/**
 * Référentiel des balises (ADM-03, décision §15.15) : la logique de l'écran qui se raisonne
 * SANS le DOM.
 *
 * Une balise désigne sa donnée par une **source**, de deux sortes :
 *   • une donnée préparée par ETIC Docs, entrée du catalogue servi par
 *     `GET /balises/sources` — éventuellement suivie d'un rang (`phases[2].titre`) ;
 *   • une propriété du portail HubSpot, `hubspot.<provenance>.<nom interne>`.
 *
 * L'écran la fait choisir en deux temps — la provenance, puis la donnée — et ce module passe
 * de ce choix à la source enregistrée et retour, dit quels formats la saisie admet, et filtre
 * les listes au clavier.
 */
import type {
  Balise,
  FormatBalise,
  ProprieteHubSpot,
  ProvenanceBalise,
  SourceBalise,
} from "../types/api";
import { capitaliser, correspondance, normaliserRecherche } from "@etic-insa/ui";
import { FORMATS_BALISE } from "./libelles";

/* -- Tiroir d'une balise, par l'URL ---------------------------------------------- */

/** Ce qu'ouvre le tiroir : une balise à modifier, une création (clé proposée, ou vide), ou
 *  une balise de l'URL encore en lecture (`undefined`) ou introuvable (`null`). */
export type OuvertureBalise = { balise: Balise } | { cle: string } | { absente: null | undefined };

/** Valeur de `?balise=` qui ouvre le tiroir sur une création. */
export const NOUVELLE_BALISE = "nouvelle";

/**
 * Ce qu'ouvre `?balise=`, comme les autres tiroirs pilotés par l'URL (`useDetailSheet`) : un
 * identifiant que le référentiel lu ne connaît pas, ou un référentiel en échec, ouvre le
 * tiroir sur « introuvable » au lieu de l'ignorer. `null` : tiroir fermé.
 */
export function lireOuvertureBalise(
  parametre: string | null,
  cleCreation: string,
  referentiel: { data?: readonly Balise[]; isSuccess: boolean; isError: boolean },
): OuvertureBalise | null {
  if (parametre === null) return null;
  if (parametre === NOUVELLE_BALISE) return { cle: cleCreation };
  const balise = referentiel.data?.find((candidate) => String(candidate.id) === parametre);
  if (balise) return { balise };
  return { absente: referentiel.isSuccess || referentiel.isError ? null : undefined };
}

/* -- Clé ----------------------------------------------------------------------- */

/** Clé saisie : une balise collée depuis le template (`{{date_signature}}`) perd ses
 *  accolades, que la clé n'inclut pas. */
export function nettoyerCle(texte: string): string {
  const trouve = /^\s*\{\{(.*)\}\}\s*$/.exec(texte);
  return trouve ? (trouve[1] ?? "") : texte;
}

/* -- Propriétés du portail ----------------------------------------------------- */

/** Préfixe d'une source qui désigne une propriété du portail (`PREFIXE_HUBSPOT` du serveur). */
const PREFIXE_HUBSPOT = "hubspot.";

/** Nom interne d'une propriété HubSpot, tel que le portail l'impose et que le serveur le
 *  vérifie : minuscules, chiffres et `_`, une lettre en tête. */
const MOTIF_NOM_PROPRIETE = /^[a-z][a-z0-9_]{0,99}$/;

export function nomProprieteValide(nom: string): boolean {
  return MOTIF_NOM_PROPRIETE.test(nom);
}

/* -- Saisie de la source ------------------------------------------------------- */

/**
 * La source en cours de choix, telle que l'écran la demande : une provenance, puis SOIT une
 * propriété du portail, SOIT une entrée du catalogue et son rang éventuel.
 */
export interface SaisieSource {
  provenance: ProvenanceBalise | null;
  /** Nom interne d'une propriété du portail ; `null` quand la donnée vient du catalogue. */
  propriete: string | null;
  /** Chemin d'une entrée du catalogue (`phases[].titre`) ; `null` pour une propriété. */
  chemin: string | null;
  /** Rang d'un élément de liste, compté à partir de 1 ; vide pour la liste entière. */
  rang: string;
}

/** Une entrée du catalogue, par son chemin. */
export function entreeCatalogue(
  chemin: string | null,
  catalogue: readonly SourceBalise[] | undefined,
): SourceBalise | undefined {
  if (chemin === null) return undefined;
  return catalogue?.find((source) => source.chemin === chemin);
}

/** Un rang vide (toute la liste) ou un entier à partir de 1. */
export function rangValide(rang: string): boolean {
  const valeur = rang.trim();
  return valeur === "" || /^[1-9]\d*$/.test(valeur);
}

/** La saisie porte un rang qui compte : sur une entrée indexable seulement. */
function avecRang(saisie: SaisieSource, entree: SourceBalise | undefined): boolean {
  return entree !== undefined && entree.indexable && saisie.rang.trim() !== "";
}

/**
 * Source à enregistrer pour une saisie, ou `null` tant qu'elle n'est pas complète.
 *
 * Le rang est **positionnel et commence à 1** : `phases[1]` est la première phase du
 * document. Deux formes seulement, celles que le serveur reconnaît : `phases` → `phases[2]`,
 * `phases[].titre` → `phases[2].titre`. Un rang vide laisse le chemin intact : toute la liste.
 */
export function composerSource(saisie: SaisieSource): string | null {
  if (saisie.propriete !== null) {
    const nom = saisie.propriete.trim();
    if (saisie.provenance === null || !nomProprieteValide(nom)) return null;
    return `${PREFIXE_HUBSPOT}${saisie.provenance}.${nom}`;
  }
  const chemin = saisie.chemin?.trim() ?? "";
  if (chemin === "" || !rangValide(saisie.rang)) return null;
  const rang = saisie.rang.trim();
  if (rang === "") return chemin;
  return chemin.includes("[]") ? chemin.replace("[]", `[${rang}]`) : `${chemin}[${rang}]`;
}

/**
 * Opération inverse de `composerSource`, pour rouvrir une balise enregistrée. Une propriété du
 * portail est servie décomposée par le serveur (`provenance`, `propriete_hubspot`).
 *
 * `phases[2].titre` revient à l'entrée `phases[].titre` et au rang `2`, `phases[2]` à
 * l'entrée `phases`. Une source que le catalogue ne connaît pas est rendue telle quelle comme
 * chemin : l'enregistrer de nouveau la ferait refuser en la nommant, plutôt que de la perdre.
 */
export function decomposerSource(
  balise: Pick<Balise, "source" | "provenance" | "propriete_hubspot">,
  catalogue: readonly SourceBalise[] | undefined,
): SaisieSource {
  const { source, provenance } = balise;
  if (balise.propriete_hubspot !== null) {
    return { provenance, propriete: balise.propriete_hubspot, chemin: null, rang: "" };
  }
  const direct = entreeCatalogue(source, catalogue);
  if (direct) return { provenance: direct.provenance, propriete: null, chemin: source, rang: "" };
  const trouve = /^(.*)\[(\d+)\](.*)$/.exec(source);
  if (trouve) {
    const [, racine = "", rang = "", suite = ""] = trouve;
    const entree = entreeCatalogue(suite === "" ? racine : `${racine}[]${suite}`, catalogue);
    if (entree) return { provenance: entree.provenance, propriete: null, chemin: entree.chemin, rang };
  }
  return { provenance, propriete: null, chemin: source, rang: "" };
}

/* -- Formats ------------------------------------------------------------------- */

/**
 * Formats que la saisie admet, dans l'ordre des libellés ; vide tant qu'aucune donnée n'est
 * choisie.
 *
 * Avec un RANG, ce sont les formats d'un ÉLÉMENT qui font foi : `phases[].prix_phase` est une
 * liste, `phases[2].prix_phase` un montant. Une propriété du portail admet `formatsPropriete`.
 */
export function formatsAdmis(
  saisie: SaisieSource,
  catalogue: readonly SourceBalise[] | undefined,
  formatsPropriete: readonly FormatBalise[],
): FormatBalise[] {
  let admis: readonly FormatBalise[] = [];
  if (saisie.propriete !== null) {
    admis = formatsPropriete;
  } else {
    const entree = entreeCatalogue(saisie.chemin, catalogue);
    if (entree) admis = avecRang(saisie, entree) ? entree.formats_admis_element : entree.formats_admis;
  }
  return FORMATS_BALISE.filter((format) => admis.includes(format));
}

/** Format qui convient à la donnée choisie : celui que le portail conseille pour une
 *  propriété, le défaut du catalogue (d'un élément, s'il y a un rang) sinon. */
export function formatParDefaut(
  saisie: SaisieSource,
  catalogue: readonly SourceBalise[] | undefined,
  propriete?: ProprieteHubSpot,
): FormatBalise {
  if (saisie.propriete !== null) return propriete?.format_conseille ?? "texte";
  const entree = entreeCatalogue(saisie.chemin, catalogue);
  if (!entree) return "texte";
  if (avecRang(saisie, entree)) return entree.format_defaut_element ?? "texte";
  return entree.format_defaut;
}

/**
 * Format à retenir quand la donnée change.
 *
 * Tant que le membre n'a pas choisi de format, il suit la donnée : une propriété date se rend
 * en date sans qu'on y pense. Un format choisi — à la main, ou celui d'une balise rouverte —
 * est gardé s'il reste admis : le changer sans nécessité serait une surprise.
 */
export function formatApresChangementDeSource(
  format: FormatBalise,
  choisi: boolean,
  admis: readonly FormatBalise[],
  defaut: FormatBalise,
): FormatBalise {
  return choisi && admis.includes(format) ? format : defaut;
}

/* -- Listes et recherche ------------------------------------------------------- */

/** Données préparées d'une provenance, dans l'ordre du catalogue. */
export function sourcesDeProvenance(
  catalogue: readonly SourceBalise[] | undefined,
  provenance: ProvenanceBalise | null,
): SourceBalise[] {
  if (provenance === null) return [];
  return (catalogue ?? []).filter((source) => source.provenance === provenance);
}

/**
 * Libellé d'une donnée sans sa provenance quand l'écran la montre déjà à côté : sous le badge
 * « Intervenant », « Intervenant - prénom » se lit « Prénom ». Le serveur garde le préfixe,
 * dont ont besoin les messages de génération, lus hors de tout contexte.
 */
export function sansProvenance(libelle: string, libelleProvenance: string): string {
  const prefixe = `${libelleProvenance} - `;
  if (libelleProvenance === "" || !libelle.startsWith(prefixe)) return libelle;
  return capitaliser(libelle.slice(prefixe.length));
}

/**
 * Le libellé de la donnée redit-il le titre de la balise ? Comparaison sans casse, accents ni
 * espaces de bord (celle des recherches), avec le libellé complet comme avec sa forme sans
 * provenance : la donnée n'en garde alors que le badge de provenance.
 */
export function donneeRepeteTitre(
  titre: string,
  libelleDonnee: string,
  libelleProvenance: string,
): boolean {
  const cible = normaliserRecherche(titre);
  return (
    cible !== "" &&
    (normaliserRecherche(libelleDonnee) === cible ||
      normaliserRecherche(sansProvenance(libelleDonnee, libelleProvenance)) === cible)
  );
}

/** Propriétés du portail dont le libellé ou le nom interne contient la recherche. */
export function filtrerProprietes(
  proprietes: readonly ProprieteHubSpot[],
  recherche: string,
): ProprieteHubSpot[] {
  const correspond = correspondance(recherche);
  return proprietes.filter((propriete) => correspond(propriete.libelle, propriete.nom));
}

/** Données préparées dont le libellé ou le chemin contient la recherche. */
export function filtrerSources(sources: readonly SourceBalise[], recherche: string): SourceBalise[] {
  const correspond = correspondance(recherche);
  return sources.filter((source) => correspond(source.libelle, source.chemin));
}

/**
 * Balises de la page, filtrées dans le navigateur : la liste est servie d'un bloc.
 *
 * La recherche porte sur le titre, la clé, la description, le libellé de la donnée tel que
 * l'écran l'affiche (`libelleDonnee`) et le nom interne d'une propriété du portail.
 */
export function filtrerBalises(
  balises: readonly Balise[],
  {
    recherche,
    provenance,
  }: { recherche: string; provenance: ProvenanceBalise | null },
  libelleDonnee: (balise: Balise) => string,
): Balise[] {
  const correspond = correspondance(recherche);
  return balises.filter(
    (balise) =>
      (provenance === null || balise.provenance === provenance) &&
      correspond(
        balise.titre,
        balise.cle,
        libelleDonnee(balise),
        balise.propriete_hubspot,
        balise.description,
      ),
  );
}
