/**
 * Place des avenants dans une liste de documents (§5.3, §15.14).
 *
 * Le serveur sert chaque document à plat, avec `document_parent_id` et `rang_avenant` (1 pour
 * AV1) sur l'avenant. La carte range chaque avenant **sous son document d'origine**, dans l'ordre
 * de son rang, et affiche ce rang tel qu'il est servi : elle ne compte rien.
 *
 * Un avenant dont l'origine n'est pas dans la même liste (liste tronquée) reste à sa place.
 */

import type { DocumentCarte, DocumentResume } from './api/types.ts';

/** Ce que le rangement lit d'un document : l'aperçu (`DocumentResume`) comme la carte d'étude. */
type Rangeable = Pick<
  DocumentResume,
  'id' | 'document_parent_id' | 'rang_avenant'
>;

export interface LigneDocument<TDocument extends Rangeable = DocumentResume> {
  /* Même nom que dans les listes de documents ; aucun accès au DOM n'est en jeu. */
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: TDocument;
  /** Vrai pour un avenant affiché sous son document d'origine. */
  sousSonOrigine: boolean;
}

/** Rang servi, les avenants sans rang en dernier (ordre de la liste conservé à égalité). */
function parRang(a: Rangeable, b: Rangeable): number {
  return (
    (a.rang_avenant ?? Number.POSITIVE_INFINITY) -
    (b.rang_avenant ?? Number.POSITIVE_INFINITY)
  );
}

export function ordonnerAvecAvenants<TDocument extends Rangeable>(
  documents: readonly TDocument[],
): LigneDocument<TDocument>[] {
  const parId = new Map(documents.map((document) => [document.id, document]));
  // Rangé sous son origine seulement si celle-ci est dans la liste et n'est pas elle-même rangée
  // sous une autre : un document ne peut ainsi ni disparaître de la liste ni y figurer deux fois.
  const avenantsParOrigine = new Map<number, TDocument[]>();
  const ranges = new Set<number>();
  for (const document of documents) {
    const origine =
      document.document_parent_id === null
        ? undefined
        : parId.get(document.document_parent_id);
    if (origine !== undefined && origine.document_parent_id === null) {
      const avenants = avenantsParOrigine.get(origine.id) ?? [];
      avenants.push(document);
      avenantsParOrigine.set(origine.id, avenants);
      ranges.add(document.id);
    }
  }

  const lignes: LigneDocument<TDocument>[] = [];
  for (const document of documents) {
    if (ranges.has(document.id)) {
      continue;
    }
    lignes.push({ document, sousSonOrigine: false });
    const avenants = avenantsParOrigine.get(document.id) ?? [];
    for (const avenant of avenants.sort(parRang)) {
      lignes.push({ document: avenant, sousSonOrigine: true });
    }
  }
  return lignes;
}

/**
 * Code affiché d'un document, à partir de celui que sert le serveur (`type_code_affiche`) :
 * `CE AV2` pour le deuxième avenant d'une CE, `CE RU` pour sa rupture (sans rang), `CE` sinon.
 */
export function codeAffiche(
  document: Pick<DocumentCarte, 'rang_avenant' | 'type_code_affiche'>,
): string {
  return document.rang_avenant === null
    ? document.type_code_affiche
    : `${document.type_code_affiche}${document.rang_avenant}`;
}
