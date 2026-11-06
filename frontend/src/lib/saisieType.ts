/**
 * Saisie de la page d'un type de document : propriétés, template(s), place parmi les avenants et
 * balises employées, enregistrées d'un seul geste. Trois routes au serveur — `PATCH` du type,
 * `PUT` de ses avenants, `PUT` de ses balises — et seules les parties modifiées partent.
 */
import { TYPES_CONTRAT, parTypeContrat } from "./libelles";
import { roleAvenants, type RoleAvenants } from "./typesDocument";
import type {
  AvenantsTypeEcriture,
  FamilleDocument,
  RoleDestinataire,
  TypeContrat,
  TypeDocument,
  TypeDocumentMaj,
} from "../types/api";

export interface SaisieType {
  libelle: string;
  famille: FamilleDocument;
  role_destinataire: RoleDestinataire;
  /** Un template par type de contrat, plutôt qu'un seul pour tous. */
  parContrat: boolean;
  /** Le template pour tous les contrats ; chaîne vide : aucun. Gardé quand on passe « par
   *  contrat », pour le retrouver en revenant à un seul template. */
  template: string;
  /** Le template de chaque type de contrat ; chaîne vide : aucun. */
  templates: Record<TypeContrat, string>;
  role: RoleAvenants;
  /** Types que ce type complète, s'il est un avenant. */
  parents: number[];
  /** Types qui le complètent, s'il reçoit des avenants. */
  avenants: number[];
  /** Balises que le type emploie. */
  balises: number[];
}

export function saisieDe(type: TypeDocument): SaisieType {
  const template = type.template_drive_file_id ?? "";
  const parContrat = TYPES_CONTRAT.some((contrat) => type.templates_contrat[contrat]);
  return {
    libelle: type.libelle,
    famille: type.famille,
    role_destinataire: type.role_destinataire,
    parContrat,
    template,
    // Un type qui a les deux — un template, et celui d'un contrat qui le remplace — s'affiche
    // par contrat, chaque contrat avec le template qu'il retient : celui du type à défaut.
    templates: parTypeContrat(
      (contrat) => type.templates_contrat[contrat] || (parContrat ? template : ""),
    ),
    role: roleAvenants(type),
    parents: type.types_parents_ids,
    avenants: type.types_avenant_ids,
    balises: type.balises_ids,
  };
}

/** Le template que retiendra chaque contrat (`services/types_document.py::template_pour`). */
export function retenus(saisie: Pick<SaisieType, "parContrat" | "template" | "templates">) {
  return saisie.parContrat ? saisie.templates : parTypeContrat(() => saisie.template);
}

/**
 * Champs de template à envoyer : rien si chaque contrat retient le même template qu'avant —
 * passer « par contrat » puis revenir n'est pas une modification, et un type qui a les deux
 * sortes de template ne les réécrit pas quand on ne fait que le renommer. Sinon, l'écart entre
 * ce que porte le type et la cible de la saisie : par contrat, pas de template pour tous, et
 * inversement.
 */
function templatesModifies(
  saisie: SaisieType,
  type: TypeDocument,
): Pick<TypeDocumentMaj, "template_drive_file_id" | "templates_contrat"> {
  const avant = retenus(saisieDe(type));
  const apres = retenus(saisie);
  if (TYPES_CONTRAT.every((contrat) => avant[contrat] === apres[contrat])) return {};

  const template = saisie.parContrat ? null : saisie.template || null;
  const cible = parTypeContrat((contrat) =>
    saisie.parContrat ? saisie.templates[contrat] || null : null,
  );
  const contrats = TYPES_CONTRAT.filter(
    (contrat) => cible[contrat] !== (type.templates_contrat[contrat] || null),
  );
  return {
    ...(template !== (type.template_drive_file_id || null)
      ? { template_drive_file_id: template }
      : {}),
    ...(contrats.length > 0
      ? { templates_contrat: Object.fromEntries(contrats.map((c) => [c, cible[c]])) }
      : {}),
  };
}

/**
 * Ce que le `PATCH` du type doit porter : les seuls champs modifiés. Renvoyer le template
 * inchangé le ferait revérifier dans le Drive, et l'enregistrement échouerait si Google ne
 * répond pas alors qu'on ne voulait que renommer le type.
 */
export function proprietesModifiees(saisie: SaisieType, type: TypeDocument): TypeDocumentMaj {
  const libelle = saisie.libelle.trim();
  return {
    ...(libelle !== type.libelle ? { libelle } : {}),
    ...(saisie.famille !== type.famille ? { famille: saisie.famille } : {}),
    ...(saisie.role_destinataire !== type.role_destinataire
      ? { role_destinataire: saisie.role_destinataire }
      : {}),
    ...templatesModifies(saisie, type),
  };
}

function memes(a: readonly number[], b: readonly number[]): boolean {
  return a.length === b.length && a.every((id) => b.includes(id));
}

/** Le corps du `PUT` des avenants, s'ils ont changé ; `null` sinon. Seule la liste du rôle
 *  choisi part, l'autre vide. */
export function avenantsModifies(
  saisie: SaisieType,
  type: TypeDocument,
): AvenantsTypeEcriture | null {
  const corps = {
    accepte_avenants: saisie.role === "recoit",
    types_parents_ids: saisie.role === "avenant" ? saisie.parents : [],
    types_avenant_ids: saisie.role === "recoit" ? saisie.avenants : [],
  };
  const inchange =
    saisie.role === roleAvenants(type) &&
    memes(corps.types_parents_ids, type.types_parents_ids) &&
    memes(corps.types_avenant_ids, type.types_avenant_ids);
  return inchange ? null : corps;
}

/** Balises ajoutées à la saisie et retirées d'elle, par rapport à ce que le type emploie. */
export function balisesModifiees(
  saisie: SaisieType,
  type: TypeDocument,
): { ajoutees: number[]; retirees: number[] } {
  return {
    ajoutees: saisie.balises.filter((id) => !type.balises_ids.includes(id)),
    retirees: type.balises_ids.filter((id) => !saisie.balises.includes(id)),
  };
}

/** Saisie à compléter avant d'enregistrer : un libellé vide, un avenant sans type complété. */
export function saisieIncomplete(saisie: SaisieType): string | null {
  if (saisie.libelle.trim() === "") return "Le libellé est vide.";
  if (saisie.role === "avenant" && saisie.parents.length === 0) {
    return "Choisissez le type que cet avenant complète.";
  }
  return null;
}

/**
 * Passer « par contrat » reprend le template de tous dans chaque contrat, sauf à retrouver les
 * templates par contrat d'avant (choisir un template pour tous les remplace) ; revenir à un seul
 * template reprend, à défaut de template pour tous, le premier template d'un contrat.
 */
export function basculerParContrat(saisie: SaisieType, parContrat: boolean): SaisieType {
  if (parContrat) {
    const vides = TYPES_CONTRAT.every((contrat) => saisie.templates[contrat] === "");
    return {
      ...saisie,
      parContrat,
      templates: vides ? parTypeContrat(() => saisie.template) : saisie.templates,
    };
  }
  const premier = TYPES_CONTRAT.map((contrat) => saisie.templates[contrat]).find(Boolean) ?? "";
  return { ...saisie, parContrat, template: saisie.template || premier };
}
