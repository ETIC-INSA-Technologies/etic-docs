import type { EvenementAudit } from "../../types/api";

/**
 * Nom de chaque type de cible du journal (`services/audit.py`, `CIBLE_*`). Le serveur ne sert
 * pas de libellé pour la cible : un type inconnu s'affiche tel quel.
 */
const NOMS_CIBLE: Record<string, string> = {
  etude: "Étude",
  document: "Document",
  type_document: "Type de document",
  balise: "Balise",
  incoherence: "Incohérence",
  analyse_phasage: "Analyse du phasage",
  parametre: "Paramètre",
  liaison_compte: "Liaison de compte",
};

/** Types de cible proposés au filtre, par leur nom. */
export const TYPES_CIBLE = Object.entries(NOMS_CIBLE).map(([valeur, libelle]) => ({
  valeur,
  libelle,
}));

export function nomCible(type: string): string {
  return NOMS_CIBLE[type] ?? type;
}

function texte(valeur: unknown): string | null {
  if (typeof valeur === "number") return String(valeur);
  return typeof valeur === "string" && valeur !== "" ? valeur : null;
}

/**
 * Ce qui désigne la cible pour un lecteur (R11), lu dans le contexte que le serveur enregistre
 * avec l'événement : numéro d'étude, code du type, clé de balise. `null` quand le contexte ne
 * le dit pas : la cible se nomme alors par son type seul, jamais par son identifiant en base.
 */
export function designationCible(evenement: EvenementAudit): string | null {
  const details = evenement.details ?? {};
  switch (evenement.cible_type) {
    case "etude":
      return texte(details.numero) ?? texte(details.nouveau_numero);
    case "type_document":
      return texte(details.code) ?? texte(details.type_code);
    case "document": {
      const morceaux = [texte(details.type_code), texte(details.etude_numero)].filter(Boolean);
      return morceaux.length > 0 ? morceaux.join(" · ") : null;
    }
    case "balise":
      return texte(details.cle);
    default:
      return null;
  }
}

/**
 * Où ouvrir la cible d'un événement dans l'admin, quand elle y a une adresse. Une suppression
 * ne mène nulle part : sa cible n'existe plus. Une balise n'a pas d'adresse propre.
 */
export function adresseCible(evenement: EvenementAudit): string | null {
  if (evenement.action.endsWith(".suppression")) return null;
  const id = encodeURIComponent(evenement.cible_id);
  switch (evenement.cible_type) {
    case "etude":
      return `/etudes/${id}`;
    case "document":
      return `/documents?document=${id}`;
    case "type_document":
      return `/types-document/${id}`;
    case "incoherence":
      return `/incoherences?toutes=1&incoherence=${id}`;
    default:
      return null;
  }
}
