/**
 * Clés de cache du référentiel (types de documents, balises), en un seul module sans
 * dépendance : les hooks des deux s'invalident l'un l'autre, et une clé recopiée dériverait.
 */
import type { ParamsTypesDocument, ProvenanceBalise } from "../types/api";

export const clesTypesDocument = {
  tout: () => ["types-document"] as const,
  liste: (params: ParamsTypesDocument) => ["types-document", "liste", params] as const,
  // Hors du préfixe : écrire un type ne change pas le texte de son template, et l'invalider
  // relirait Google à chaque ajout de balise.
  balisesTemplate: (id: number, typeContrat: string | null = null) =>
    ["template-types-document", id, typeContrat] as const,
  templates: () => ["templates-drive"] as const,
  dossierTemplates: () => ["templates-drive-dossier"] as const,
};

export const clesBalises = {
  tout: () => ["balises"] as const,
  liste: () => ["balises", "liste"] as const,
  sources: () => ["balises-sources"] as const,
  proprietes: (provenance: ProvenanceBalise) => ["balises-proprietes", provenance] as const,
};
