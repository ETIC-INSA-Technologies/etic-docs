/**
 * Ce que la famille d'un type de document décide (§5.3, MET-16, GEN-03).
 *
 * Deux règles seulement, mais elles valent pour l'import (ADM-02), la génération (ADM-06)
 * et la configuration du référentiel (ADM-03) — d'où ce module partagé plutôt qu'une
 * constante recopiée dans chaque écran : une divergence enverrait un document dans le
 * mauvais dossier, ou proposerait de générer un type sans template.
 */
import { grouperPar, type Groupe } from "./grouper";
import type { FamilleDocument, TemplateDrive, TypeDocument } from "../types/api";

/** Famille dont les types (RM, ARM) désignent un intervenant de l'étude — et eux seuls.
 *  La famille est lue sur le type, jamais devinée de son code : l'administrateur peut
 *  rattacher un type à une autre famille (ADM-03). */
export const FAMILLE_INTERVENANT: FamilleDocument = "intervenant";

/** Vrai si ce type désigne un intervenant : le seul cas où `hubspot_contact_id` est
 *  attendu, et refusé partout ailleurs (MET-16). */
export function estTypeIntervenant(type: TypeDocument | null | undefined): boolean {
  return type?.famille === FAMILLE_INTERVENANT;
}

/** Vrai si ce type complète d'autres types : un avenant, qui se rattache toujours à un
 *  document signé de l'un d'eux (§5.3). C'est le lien qui le dit, pas la famille. */
export function estTypeAvenant(type: TypeDocument | null | undefined): boolean {
  return (type?.types_parents_ids ?? []).length > 0;
}

/**
 * Types que la génération peut produire depuis le choix général : ceux que le serveur dit
 * **générables** (non archivés, dotés d'un template, pas des factures — GEN-03), et qui ne
 * sont **pas des avenants** : un avenant ne se génère que depuis son document d'origine
 * (« + » sur le document).
 */
export function typesGenerables(types: readonly TypeDocument[] | undefined): TypeDocument[] {
  return (types ?? []).filter((type) => type.generable && !estTypeAvenant(type));
}

/* -- Template Drive d'un type (ADM-03, §8.3) ------------------------------ */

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
  if (type.template_drive_file_id === null) return undefined;
  return (templates ?? []).find((t) => t.drive_file_id === type.template_drive_file_id);
}

/**
 * État du template d'un type, tel que la liste et la page du type le montrent :
 *
 *   • `non_generable` : une facture, qui ne se génère pas et n'a jamais de template ;
 *   • `aucun` : rien n'est associé ;
 *   • `valide` : associé et toujours dans le dossier Templates du Drive ;
 *   • `introuvable` : associé, mais le Drive ne le propose plus (déplacé, à la corbeille) ;
 *   • `inconnu` : associé, et la liste du Drive n'est pas là (chargement, Google muet) — on
 *     ne sait pas s'il existe encore, et l'écran ne l'invente pas.
 */
export type EtatTemplate = "non_generable" | "aucun" | "valide" | "introuvable" | "inconnu";

/**
 * Les types de cette famille se génèrent-ils ? Non pour les factures (trésorerie), qui
 * s'importent et n'ont jamais de template — la règle du serveur (`est_generable`), qu'un écran
 * applique à une famille en cours de saisie, avant toute réponse.
 */
export function familleGenerable(famille: FamilleDocument): boolean {
  return famille !== "tresorerie";
}

export function etatTemplate(
  type: TypeDocument,
  templates: readonly TemplateDrive[] | undefined,
): EtatTemplate {
  if (!familleGenerable(type.famille)) return "non_generable";
  if (type.template_drive_file_id === null) return "aucun";
  if (templates === undefined) return "inconnu";
  return templateAssocie(type, templates) ? "valide" : "introuvable";
}

/* -- Place d'un type parmi les avenants ----------------------------------- */

/** Un type reçoit des avenants, en est un, ou ni l'un ni l'autre — jamais deux à la fois. */
export type RoleAvenants = "aucun" | "recoit" | "avenant";

export function roleAvenants(type: TypeDocument): RoleAvenants {
  if (type.accepte_avenants) return "recoit";
  return estTypeAvenant(type) ? "avenant" : "aucun";
}

/** Un avenant de la famille « intervenant » complète un document de la même famille, et
 *  seulement lui : les deux types sont du même côté de cette frontière. */
function famillesCompatibles(a: TypeLie, b: TypeLie): boolean {
  return (a.famille === FAMILLE_INTERVENANT) === (b.famille === FAMILLE_INTERVENANT);
}

/** Ce que les règles de liens lisent d'un type — un type en cours de création n'a pas encore
 *  d'identifiant (`null`). */
type TypeLie = { id: number | null; famille: FamilleDocument };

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
