/**
 * HUB-10 — « Exporter en PDF » un document généré (GEN-05), et le lien du PDF **à côté du
 * document** une fois l'export fait.
 *
 * Trois états, dans cet ordre :
 *
 * - le document porte déjà un PDF (`lien_pdf`) : les deux fichiers s'ouvrent côte à côte, comme
 *   GEN-05 le demande ;
 * - le document a été **généré** par ETIC Docs et n'a pas encore de PDF : l'action est proposée à
 *   un utilisateur `eticdocs.write` ;
 * - le document a été **importé** : rien. ETIC Docs n'exporte que ce qu'il a produit (GEN-05), et
 *   le serveur refuse l'export d'un fichier qu'il n'a pas créé — c'est `origine` qui le dit.
 *
 * Un `eticdocs.read` voit le lien d'un PDF déjà produit, et aucun bouton : l'export est une
 * écriture (§7.1). Une incohérence ouverte retire le bouton aussi, jamais le lien (§5.1.1).
 */

import { Link, LoadingButton } from '@hubspot/ui-extensions';

import type { DocumentCarte } from '../../api/types.ts';

interface ProprietesExportPdf {
  /* Même nom que dans les listes de documents ; aucun accès au DOM n'est en jeu. */
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: DocumentCarte;
  /**
   * Déclenche l'export. Absent quand l'utilisateur ne peut pas écrire : aucun bouton n'est alors
   * rendu — seul le lien d'un PDF déjà produit reste visible.
   */
  onExporter?: (documentId: number) => void;
  /** Identifiant du document dont l'export tourne, pour n'animer que son bouton. */
  exportEnCours?: number | null;
}

export function ExportPdf({
  document,
  onExporter,
  exportEnCours,
}: ProprietesExportPdf) {
  // Lecture défensive, comme partout dans la carte : un champ absent dégrade l'affichage, il ne
  // fait jamais rendre un lien vide (NFR-06).
  const lienPdf = document.lien_pdf ?? null;
  if (lienPdf !== null) {
    return <Link href={{ url: lienPdf, external: true }}>Ouvrir le PDF</Link>;
  }

  if (document.origine !== 'genere' || onExporter === undefined) {
    return null;
  }

  // Un seul export à la fois : le contexte rendu par l'un écraserait celui de l'autre.
  const occupe = typeof exportEnCours === 'number';

  return (
    <LoadingButton
      variant="secondary"
      size="xs"
      loading={exportEnCours === document.id}
      disabled={occupe}
      onClick={() => {
        onExporter(document.id);
      }}
    >
      Exporter en PDF
    </LoadingButton>
  );
}
