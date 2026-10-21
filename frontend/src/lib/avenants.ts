/**
 * Avenants d'une liste de documents (§5.3) : un avenant se rattache toujours au document
 * d'origine qu'il complète, et porte son rang parmi les avenants de ce document
 * (`rang_avenant`, servi par le serveur).
 */
import type { Document, TypeAvenant } from "../types/api";

/** « Faire un avenant » : le type d'avenant choisi, et le document signé qu'il complète. */
export interface AvenantDemande {
  parent: Pick<Document, "id" | "nom_fichier">;
  type: TypeAvenant;
}

/** Une ligne d'une liste ordonnée : le document, et son rang s'il est l'avenant d'un document
 *  de la liste. */
export interface LigneAvenant {
  document: Document;
  rang: string | null;
}

/**
 * Chaque document suivi de ses avenants, dans l'ordre de leur rang. Un avenant dont le
 * document d'origine n'est pas dans la liste reste à sa place, sans rang.
 */
export function ordonnerAvecAvenants(documents: readonly Document[]): LigneAvenant[] {
  const ids = new Set(documents.map((document) => document.id));
  const rattache = (document: Document) =>
    document.document_parent_id != null && ids.has(document.document_parent_id);
  const avenantsDe = new Map<number, Document[]>();
  for (const avenant of documents.filter(rattache)) {
    const parent = avenant.document_parent_id as number;
    avenantsDe.set(parent, [...(avenantsDe.get(parent) ?? []), avenant]);
  }
  // Une rupture n'a pas de rang (§15.29) : elle se range après les avenants numérotés.
  const rang = (document: Document) => document.rang_avenant ?? Number.MAX_SAFE_INTEGER;
  return documents
    .filter((document) => !rattache(document))
    .flatMap((document) => [
      { document, rang: null },
      ...(avenantsDe.get(document.id) ?? [])
        .sort((a, b) => rang(a) - rang(b))
        .map((avenant) => ({
          document: avenant,
          rang: `${avenant.type_code_affiche ?? avenant.type_code ?? ""}${avenant.rang_avenant ?? ""}`,
        })),
    ]);
}
