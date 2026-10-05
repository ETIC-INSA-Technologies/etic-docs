/**
 * Configuration des balises d'un type de document (ADM-03, §8.3).
 *
 * Une balise porte désormais, outre sa clé et sa description, une **source** et un
 * **format** (GEN-02). La source n'est pas un chemin libre : c'est une entrée du
 * catalogue servi par `GET /types-document/sources-balises`, avec son libellé lisible
 * et les formats qu'elle admet. D'où la disparition de la saisie textuelle
 * « cle = description » : une ligne de texte ne porte pas un choix guidé, et une source
 * hors catalogue est refusée à l'enregistrement — autant ne pas la laisser saisir.
 *
 * Ce module ne contient que ce qui se raisonne SANS le DOM : composer un chemin depuis
 * une entrée du catalogue et un rang, dire quels formats une saisie admet, comparer une
 * saisie à ce que le serveur a enregistré, compter ce qui reste à configurer.
 */
import type { Balise, BaliseEcriture, FormatBalise, SourceBalise } from "../types/api";
import { grouperPar, type Groupe } from "./grouper";
import { FORMATS_BALISE } from "./libelles";

/* -- Composition d'une source -------------------------------------------------- */

/**
 * Une balise en cours d'édition : la source y est décomposée en l'entrée du catalogue
 * choisie et le rang éventuel, parce que ce sont les deux choses que l'écran demande.
 *
 * `chemin` vide vaut « à configurer » : c'est l'état de toutes les balises créées avant
 * que les sources existent, et la génération refuse alors le document en les nommant.
 */
export interface SaisieBalise {
  cle: string;
  description: string;
  /** `chemin` d'une entrée du catalogue, ou `""` tant que la balise n'est pas configurée. */
  chemin: string;
  /** Rang d'un élément de liste (`phases[1].titre`), vide pour la liste entière. */
  rang: string;
  format: FormatBalise;
}

/** Une entrée du catalogue, par son chemin. */
export function sourceDuCatalogue(
  chemin: string,
  catalogue: readonly SourceBalise[] | undefined,
): SourceBalise | undefined {
  return catalogue?.find((source) => source.chemin === chemin);
}

/**
 * Chemin à enregistrer pour une saisie : celui du catalogue, le rang inséré s'il y en a un.
 *
 * L'index est **positionnel et commence à 1** : `phases[1]` est la première phase du
 * document, quel que soit son numéro. Deux formes seulement, les seules que le serveur
 * reconnaisse pour une entrée indexable : `phases` → `phases[2]`, et `phases[].titre` →
 * `phases[2].titre`. Un rang vide laisse le chemin du catalogue intact — la liste entière.
 */
export function composerSource(saisie: SaisieBalise): string | null {
  const chemin = saisie.chemin.trim();
  if (chemin === "") return null;
  const rang = saisie.rang.trim();
  if (rang === "") return chemin;
  return chemin.includes("[]") ? chemin.replace("[]", `[${rang}]`) : `${chemin}[${rang}]`;
}

/**
 * Décompose le chemin enregistré en entrée du catalogue et rang, pour le réafficher.
 *
 * Opération inverse de `composerSource` : `phases[2].titre` revient à l'entrée
 * `phases[].titre` et au rang `2`, `phases[2]` à l'entrée `phases`. Un chemin que le
 * catalogue ne connaît pas est rendu TEL QUEL comme chemin, sans rang : l'écran le
 * signale alors comme inconnu plutôt que de le faire disparaître de la liste.
 */
export function decomposerSource(
  source: string | null | undefined,
  catalogue: readonly SourceBalise[] | undefined,
): { chemin: string; rang: string } {
  if (!source) return { chemin: "", rang: "" };
  if (sourceDuCatalogue(source, catalogue)) return { chemin: source, rang: "" };
  const trouve = /^(.*)\[(\d+)\](.*)$/.exec(source);
  if (trouve) {
    const [, racine = "", rang = "", suite = ""] = trouve;
    const candidat = suite === "" ? racine : `${racine}[]${suite}`;
    if (sourceDuCatalogue(candidat, catalogue)) return { chemin: candidat, rang };
  }
  return { chemin: source, rang: "" };
}

/**
 * Formats qu'une saisie admet, dans l'ordre des libellés.
 *
 * Sans source, aucun choix n'a de sens : les quatre formats sont proposés, le serveur
 * n'ayant rien à vérifier tant que la balise n'est pas configurée.
 *
 * Avec un RANG, ce sont les formats d'un ÉLÉMENT qui font foi : `phases[].prix_phase` est
 * une liste, `phases[2].prix_phase` un montant. Le catalogue sert les deux.
 */
export function formatsAdmis(
  saisie: SaisieBalise,
  catalogue: readonly SourceBalise[] | undefined,
): FormatBalise[] {
  const tous = FORMATS_BALISE;
  if (saisie.chemin.trim() === "") return tous;
  const source = sourceDuCatalogue(saisie.chemin, catalogue);
  if (!source) return tous;
  const admis = avecRang(saisie, source) ? source.formats_admis_element : source.formats_admis;
  if (admis.length === 0) return tous;
  return tous.filter((format) => admis.includes(format));
}

/** Un rang n'a d'effet que sur une source indexable. */
function avecRang(saisie: SaisieBalise, source: SourceBalise): boolean {
  return source.indexable && saisie.rang.trim() !== "";
}

/** Format à retenir quand la source change : celui de la source, sauf si l'actuel convient
 *  toujours — changer un format déjà choisi sans nécessité serait une surprise. */
export function formatApresChangementDeSource(
  saisie: SaisieBalise,
  catalogue: readonly SourceBalise[] | undefined,
): FormatBalise {
  const admis = formatsAdmis(saisie, catalogue);
  if (admis.includes(saisie.format)) return saisie.format;
  const source = sourceDuCatalogue(saisie.chemin, catalogue);
  const parDefaut =
    source && avecRang(saisie, source) ? source.format_defaut_element : source?.format_defaut;
  return parDefaut ?? admis[0] ?? "texte";
}

/**
 * Sources proposables pour un type : le catalogue entier pour un type de la famille
 * `intervenant`, privé des données de l'intervenant pour les autres.
 *
 * Le serveur les accepterait (il ne vérifie que l'existence du chemin), mais une balise
 * `intervenant.nom` sur une convention d'étude ne serait jamais remplie : le document
 * d'étude n'a pas d'intervenant, et la génération le refuserait en la nommant. Ne pas la
 * proposer vaut mieux que la laisser choisir.
 */
export function sourcesProposables(
  catalogue: readonly SourceBalise[] | undefined,
  { documentIntervenant }: { documentIntervenant: boolean },
): SourceBalise[] {
  return (catalogue ?? []).filter((source) => documentIntervenant || !source.intervenant);
}

/** Sources groupées par provenance, dans l'ordre du catalogue : la liste déroulante se lit
 *  par origine (« HubSpot », « Phasage technique »…), pas en un bloc de cent lignes. */
export function grouperSources(sources: readonly SourceBalise[]): Groupe<SourceBalise>[] {
  return grouperPar(
    sources,
    (source) => source.origine,
    (source) => source.origine_libelle,
  );
}

/* -- Saisie ↔ contrat ---------------------------------------------------------- */

/** Balise enregistrée → ligne de saisie, telle que l'éditeur la montre. */
export function saisieDepuisBalise(
  balise: Balise,
  catalogue: readonly SourceBalise[] | undefined,
): SaisieBalise {
  const { chemin, rang } = decomposerSource(balise.source, catalogue);
  return {
    cle: balise.cle,
    description: balise.description ?? "",
    chemin,
    rang,
    format: balise.format,
  };
}

/** Ligne vide : une balise à nommer, dont la source reste à choisir. */
export function saisieVide(): SaisieBalise {
  return { cle: "", description: "", chemin: "", rang: "", format: "texte" };
}

/**
 * Saisie → corps du remplacement intégral (`PUT …/balises`).
 *
 * Les lignes sans clé sont ignorées plutôt que refusées : une ligne ajoutée puis laissée
 * blanche est un accident, pas une intention. Un doublon de clé, lui, n'est PAS
 * silencieusement dédoublonné — le serveur le refuse en nommant la clé fautive, et masquer
 * l'erreur ferait disparaître une balise sans que personne le voie. L'ordre des lignes est
 * l'ordre d'affichage.
 */
export function corpsBalises(saisies: readonly SaisieBalise[]): BaliseEcriture[] {
  return saisies
    .filter((saisie) => saisie.cle.trim() !== "")
    .map((saisie, index) => ({
      cle: saisie.cle.trim(),
      description: saisie.description.trim() || null,
      source: composerSource(saisie),
      format: saisie.format,
      ordre: index,
    }));
}

/**
 * Vrai si la saisie désigne exactement les balises enregistrées — mêmes clés, mêmes
 * descriptions, mêmes sources, mêmes formats, même ordre.
 *
 * Comparer les valeurs ANALYSÉES et non la saisie brute : le serveur rogne les espaces et
 * stocke une description vide à `null`, si bien que « Enregistrer » ne doit pas rester
 * actif sur une liste qu'il vient d'enregistrer. Seul l'ordre relatif compte : le serveur
 * trie par `ordre`, dont les valeurs peuvent présenter des trous si la liste a été écrite
 * par un autre client.
 */
export function memesBalises(saisies: readonly SaisieBalise[], enregistrees: Balise[]): boolean {
  const cible = enregistrees
    .slice()
    .sort((a, b) => a.ordre - b.ordre || a.cle.localeCompare(b.cle))
    .map((balise) => ({
      cle: balise.cle.trim(),
      description: balise.description?.trim() || null,
      source: balise.source?.trim() || null,
      format: balise.format,
    }));
  const corps = corpsBalises(saisies);
  return (
    corps.length === cible.length &&
    corps.every((balise, index) => {
      const attendue = cible[index];
      return (
        attendue !== undefined &&
        balise.cle === attendue.cle &&
        (balise.description ?? null) === attendue.description &&
        (balise.source ?? null) === attendue.source &&
        balise.format === attendue.format
      );
    })
  );
}

/** Balises sans source : « à configurer », et rien ne se génère tant qu'il en reste
 *  (GEN-04). Compté sur la SAISIE en cours, pas sur le serveur : c'est ce que
 *  l'administrateur est en train d'écrire qu'il doit voir. */
export function clesAConfigurer(saisies: readonly SaisieBalise[]): string[] {
  return corpsBalises(saisies)
    .filter((balise) => balise.source === null)
    .map((balise) => balise.cle);
}
