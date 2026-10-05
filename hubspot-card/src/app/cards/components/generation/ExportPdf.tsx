/**
 * HUB-10 — « Exporter en PDF » un document généré (GEN-05), et le lien du PDF **à côté du
 * document** une fois l'export fait.
 *
 * - le document porte déjà un PDF (`lien_pdf`) : les deux fichiers s'ouvrent côte à côte, comme
 *   GEN-05 le demande ;
 * - le document a été **généré** par ETIC Docs : l'export est proposé à un utilisateur
 *   `eticdocs.write` — et **réproposé** une fois le PDF produit, pour reprendre un brouillon
 *   corrigé dans Google Docs. Le serveur remplace alors l'ancien PDF ;
 * - le document a été **importé** : aucun bouton. ETIC Docs n'exporte que ce qu'il a produit
 *   (GEN-05), et le serveur refuse l'export d'un fichier qu'il n'a pas créé — c'est `origine`
 *   qui le dit.
 *
 * Un `eticdocs.read` voit le lien d'un PDF déjà produit, et aucun bouton : l'export est une
 * écriture (§7.1). Une incohérence ouverte retire le bouton aussi, jamais le lien (§5.1.1).
 */

import { Flex, Link, LoadingButton } from '@hubspot/ui-extensions';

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
  const lien =
    document.lien_pdf === null ? null : (
      <Link href={{ url: document.lien_pdf, external: true }}>
        Ouvrir le PDF
      </Link>
    );

  if (document.origine !== 'genere' || onExporter === undefined) {
    return lien;
  }

  // Un seul export à la fois : le contexte rendu par l'un écraserait celui de l'autre.
  const occupe = typeof exportEnCours === 'number';

  return (
    <Flex direction="row" gap="small" align="center" wrap="wrap">
      {lien}
      <LoadingButton
        variant="secondary"
        size="xs"
        loading={exportEnCours === document.id}
        disabled={occupe}
        onClick={() => {
          onExporter(document.id);
        }}
      >
        {lien === null ? 'Exporter en PDF' : 'Réexporter en PDF'}
      </LoadingButton>
    </Flex>
  );
}
