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

/** Templates groupés par format, dans l'ordre servi (le Drive les trie par nom) : la liste
 *  déroulante sépare les Google Docs des Google Slides, ce qui dit leur type sans colonne. */
export function grouperTemplates(templates: readonly TemplateDrive[]): Groupe<TemplateDrive>[] {
  return grouperPar(
    templates,
    (template) => template.mime_type,
    (template) => template.type_libelle,
  );
}
