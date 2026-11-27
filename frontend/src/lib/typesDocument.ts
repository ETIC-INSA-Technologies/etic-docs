/**
 * Ce que la cible et la famille d'un type de document décident (§5.3, MET-04, MET-16, GEN-03).
 *
 * Quelques règles seulement, mais elles valent pour l'import (ADM-02), la génération (ADM-06)
 * et la configuration du référentiel (ADM-03) — d'où ce module partagé plutôt qu'une
 * constante recopiée dans chaque écran : une divergence enverrait un document dans le
 * mauvais dossier, ou proposerait de générer un type sans template.
 */
import { grouperPar, type Groupe } from "@etic-insa/ui";
import { TYPES_CONTRAT } from "./libelles";
import type { FamilleDocument, TemplateDrive, TypeContrat, TypeDocument } from "../types/api";

/** Ce qu'un document désigne en plus de son étude : rien, un intervenant ou un livrable. */
export type CibleDocument = TypeDocument["cible"];

/** Famille dont un type LIBRE désigne un intervenant — celle d'un type de référence est fixée
 *  par sa nature (RM, RMAV, RMRU), et le serveur sert la cible qui en découle. */
export const FAMILLE_INTERVENANT: FamilleDocument = "intervenant";

/** Vrai si ce type désigne un intervenant : le seul cas où `hubspot_contact_id` est
 *  attendu, et refusé partout ailleurs (MET-16). La cible est lue sur le type, telle que le
 *  serveur la sert — jamais devinée de son code ni de sa famille. */
export function estTypeIntervenant(type: { cible?: CibleDocument } | null | undefined): boolean {
  return type?.cible === "intervenant";
}

/** Vrai si ce type désigne un livrable (le PVFR, MET-20) : le seul cas où `livrable_id` est
 *  attendu, et refusé partout ailleurs. */
export function estTypeLivrable(type: { cible?: CibleDocument } | null | undefined): boolean {
  return type?.cible === "livrable";
}

/** Vrai si ce type complète d'autres types : un avenant, qui se rattache toujours à un
 *  document signé de l'un d'eux (§5.3). C'est le lien qui le dit, pas la famille. */
export function estTypeAvenant(type: TypeDocument | null | undefined): boolean {
  return (type?.types_parents_ids ?? []).length > 0;
}

/** Un type désigné par son code et son libellé : « CE - Convention d'étude ». */
export function libelleTypeDocument(type: { code_affiche: string; libelle: string }): string {
  return `${type.code_affiche} - ${type.libelle}`;
}

/** Adresse de la page d'un type de document. */
export function adresseTypeDocument(typeId: string | number): string {
  return `/types-document/${typeId}`;
}

/**
 * Types que la génération peut produire depuis le choix général : ceux que le serveur dit
 * **générables** (non archivés, dotés d'un template, pas des factures — GEN-03), et qui ne
 * sont **pas des avenants** : un avenant ne se génère que depuis son document d'origine
 * (« + » sur le document). Pour une étude d'un type de contrat donné, seulement ceux que le
 * serveur dit générables pour ce contrat (`contrats_generables`) : sa nature l'admet (une CC
 * ne se génère que sur une CC…) et un template s'y applique.
 */
export function typesGenerables(
  types: readonly TypeDocument[] | undefined,
  typeContrat?: TypeContrat,
): TypeDocument[] {
  return (types ?? []).filter(
    (type) =>
      type.generable &&
      !estTypeAvenant(type) &&
      (typeContrat === undefined || type.contrats_generables.includes(typeContrat)),
  );
}

/* -- Template Drive d'un type (ADM-03, §8.3) ------------------------------ */

/** Le type a-t-il un template à lui (en plus de ceux qu'il peut avoir par contrat) ? Une chaîne
 *  blanche n'en est pas un — la règle du serveur (`types_document.template_pour`). */
export function aUnTemplate(type: TypeDocument): boolean {
  return (type.template_drive_file_id ?? "").trim() !== "";
}

/** Un fichier template d'un type, à confronter une fois à ses balises. */
export interface TemplateAComparer {
  fichier: string;
  /** Le template du type lui-même — retenu par défaut pour toute étude. */
  duType: boolean;
  /** Types de contrat pour lesquels ce fichier est choisi comme template propre. */
  contrats: TypeContrat[];
}

/**
 * Templates d'un type, **un par fichier Drive** : un même fichier choisi pour deux contrats, ou
 * le template du type repris pour un contrat, ne se lit qu'une fois (chaque lecture coûte un
 * aller-retour Drive et Docs). Le template du type d'abord, puis les contrats dans leur ordre.
 */
export function templatesAComparer(type: TypeDocument): TemplateAComparer[] {
  const parFichier = new Map<string, TemplateAComparer>();
  if (aUnTemplate(type)) {
    const fichier = type.template_drive_file_id as string;
    parFichier.set(fichier, { fichier, duType: true, contrats: [] });
  }
  for (const contrat of TYPES_CONTRAT) {
    const fichier = type.templates_contrat[contrat];
    if (!fichier) continue;
    const deja = parFichier.get(fichier);
    if (deja) deja.contrats.push(contrat);
    else parFichier.set(fichier, { fichier, duType: false, contrats: [contrat] });
  }
  return [...parFichier.values()];
}

/**
 * Le template associé à un type, retrouvé dans la liste servie par le Drive.
 *
 * `undefined` dans deux cas qu'un écran ne doit SURTOUT pas confondre : le type n'a pas de
 * template (`null` en base), ou il en a un que le Drive ne propose plus — fichier déplacé,
 * mis à la corbeille ou supprimé depuis. Le second n'est pas « rien de configuré » : c'est une
 * association devenue fautive, qu'il faut montrer telle quelle plutôt qu'effacer en silence.
 */
export function templateAssocie(
  type: TypeDocument,
  templates: readonly TemplateDrive[] | undefined,
): TemplateDrive | undefined {
  if (!aUnTemplate(type)) return undefined;
  return (templates ?? []).find((t) => t.drive_file_id === type.template_drive_file_id);
}

/** Le template qu'ouvre le badge d'un type : son seul fichier, s'il est dans le Drive. Plusieurs
 *  fichiers (un par contrat) : aucun — la page du type les nomme chacun. */
export function templateOuvrable(
  type: TypeDocument,
  templates: readonly TemplateDrive[] | undefined,
): TemplateDrive | undefined {
  const fichiers = templatesAComparer(type);
  if (fichiers.length !== 1) return undefined;
  return templates?.find((t) => t.drive_file_id === fichiers[0].fichier);
}

/**
 * État du template d'un type, tel que la liste et la page du type le montrent — un résumé de
 * l'état de **chacun** de ses templates (le sien, ceux de ses contrats) :
 *
 *   • `non_generable` : une facture ou l'autre document, qui ne se génèrent pas et n'ont
 *     jamais de template ;
 *   • `aucun` : rien n'est associé ;
 *   • `inconnu` : associé, et la liste du Drive n'est pas là (chargement, Google muet) — on
 *     ne sait pas s'ils existent encore, et l'écran ne l'invente pas ;
 *   • `introuvable` : l'un d'eux, au moins, n'est plus proposé par le Drive (déplacé, à la
 *     corbeille) ;
 *   • `valide` : le template du type, et ceux de ses contrats, sont dans le dossier Templates ;
 *   • `par_contrat` : pas de template du type, mais des templates par contrat, tous valides.
 */
export type EtatTemplate =
  | "non_generable"
  | "aucun"
  | "par_contrat"
  | "valide"
  | "introuvable"
  | "inconnu";

/**
 * Les types de cette famille se génèrent-ils ? Non pour les factures (trésorerie), qui
 * s'importent et n'ont jamais de template — la règle du serveur (`est_generable`), qu'un écran
 * applique à une famille en cours de saisie, avant toute réponse.
 */
export function familleGenerable(famille: FamilleDocument): boolean {
  return famille !== "tresorerie";
}

/**
 * Un type de cette famille peut-il recevoir un template ? Ni une facture, ni l'autre document,
 * hors catégorie : la règle du serveur (`est_generable`), appliquée à une famille en cours de
 * saisie.
 */
export function templatePossible(famille: FamilleDocument, horsCategorie: boolean): boolean {
  return familleGenerable(famille) && !horsCategorie;
}

/** Les types proposés à l'import, l'autre document en dernier : le choix quand aucun autre ne
 *  convient. L'ordre reçu est gardé pour les autres. */
export function typesPourImport(types: readonly TypeDocument[]): TypeDocument[] {
  return [...types].sort((a, b) => Number(a.hors_categorie) - Number(b.hors_categorie));
}

export function etatTemplate(
  type: TypeDocument,
  templates: readonly TemplateDrive[] | undefined,
): EtatTemplate {
  if (!templatePossible(type.famille, type.hors_categorie)) return "non_generable";
  const propre = aUnTemplate(type) ? type.template_drive_file_id : null;
  const fichiers = [propre, ...Object.values(type.templates_contrat)].filter(
    (fichier): fichier is string => Boolean(fichier),
  );
  if (fichiers.length === 0) return "aucun";
  if (templates === undefined) return "inconnu";
  const proposes = new Set(templates.map((template) => template.drive_file_id));
  if (fichiers.some((fichier) => !proposes.has(fichier))) return "introuvable";
  return propre !== null ? "valide" : "par_contrat";
}

/* -- Place d'un type parmi les avenants ----------------------------------- */

/** Un type reçoit des avenants, en est un, ou ni l'un ni l'autre — jamais deux à la fois. */
export type RoleAvenants = "aucun" | "recoit" | "avenant";

export function roleAvenants(type: TypeDocument): RoleAvenants {
  if (type.accepte_avenants) return "recoit";
  return estTypeAvenant(type) ? "avenant" : "aucun";
}

/** Un avenant qui désigne un intervenant complète un document qui en désigne un, et seulement
 *  lui : les deux types sont du même côté de cette frontière. */
function famillesCompatibles(a: TypeLie, b: TypeLie): boolean {
  return designeIntervenant(a) === designeIntervenant(b);
}

/** Cible d'un type existant, telle que servie ; celle d'un type en cours de création — un type
 *  libre — vient de sa famille. */
function designeIntervenant(type: TypeLie): boolean {
  return type.cible !== undefined
    ? estTypeIntervenant(type)
    : type.famille === FAMILLE_INTERVENANT;
}

/** Ce que les règles de liens lisent d'un type — un type en cours de création n'a pas encore
 *  d'identifiant (`null`), ni de cible servie. */
type TypeLie = { id: number | null; famille: FamilleDocument; cible?: CibleDocument };

/** Types que `type` peut compléter s'il est un avenant : ceux qui reçoivent des avenants. */
export function parentsPossibles(type: TypeLie, types: readonly TypeDocument[]) {
  return types.filter(
    (autre) => autre.id !== type.id && autre.accepte_avenants && famillesCompatibles(type, autre),
  );
}

/** Types qui peuvent compléter `type` s'il reçoit des avenants : ceux qui n'en reçoivent pas
 *  eux-mêmes — un avenant complète le document d'origine, jamais un autre avenant. */
export function avenantsPossibles(type: TypeLie, types: readonly TypeDocument[]) {
  return types.filter(
    (autre) => autre.id !== type.id && !autre.accepte_avenants && famillesCompatibles(type, autre),
  );
}

/** Templates groupés par format, dans l'ordre servi (le Drive les trie par nom) : la liste
 *  déroulante sépare les Google Docs des Google Slides, ce qui dit leur type sans colonne. */
export function grouperTemplates(templates: readonly TemplateDrive[]): Groupe<TemplateDrive>[] {
  return grouperPar(
    templates,
    (template) => template.mime_type,
    (template) => template.type_libelle,
  );
}
