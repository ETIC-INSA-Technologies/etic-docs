/**
 * Documents de la carte d'étude (HUB-01, HUB-02, HUB-10, HUB-13, §15.14) : un `Table` à une
 * colonne par information — Type, Document, Statut, PDF — et, en bout de ligne, un menu « … »
 * qui porte les actions secondaires (réexporter, faire un avenant, envoyer en signature,
 * relancer ou annuler l'envoi, supprimer). Les avenants sont rangés sous leur origine. Sous le
 * statut, le suivi de la signature électronique (SIG-09).
 *
 * Les mêmes cellules servent aux documents d'un intervenant, en lignes compactes dans la colonne
 * Documents de son tableau (`DocumentsCompacts`), où le code du type porte le lien Drive ; le statut, le lien Drive et celui du PDF sont
 * ceux de l'aperçu de la barre latérale (`components/CellulesDocument.tsx`, `LienPdf.tsx`).
 *
 * Ce qu'un document propose, le serveur le décide : seul un document `genere` s'exporte (GEN-05),
 * un avenant ne se propose que parmi `types_avenant_possibles`, une action de signature que
 * parmi `signature.actions`. La carte n'y ajoute que les drapeaux de l'étude (`useEtude()`) :
 * `ecritureOuverte` pour l'export et la signature, `generationOuverte` pour l'avenant. Une action
 * fermée n'est pas rendue.
 */

import {
  Dropdown,
  Flex,
  Link,
  LoadingButton,
  LoadingSpinner,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Text,
} from '@hubspot/ui-extensions';
import { useMemo, type ReactNode } from 'react';

import type { DocumentCarte } from '../../api/types.ts';
import {
  codeAffiche,
  ordonnerAvecAvenants,
  type LigneDocument,
} from '../../avenants.ts';
import {
  LienDocument,
  StatutDocument,
} from '../../components/CellulesDocument.tsx';
import { LienPdf } from '../../components/LienPdf.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import { formaterDate } from '../../format.ts';
import { useFenetreGeneration } from '../generation/FenetreUnique.tsx';
import { FenetreSignature, LIBELLES_SIGNATURE } from './FenetreSignature.tsx';
import { FenetreSuppression } from './FenetreSuppression.tsx';

interface ProprietesDocument {
  /* Même nom que dans les listes de documents ; aucun accès au DOM n'est en jeu. */
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: DocumentCarte;
}

/** Le PDF du document : son lien, son export s'il n'existe pas encore, ou rien. */
export function CellulePdf({ document }: ProprietesDocument) {
  const { ecritureOuverte, exportPdfEnCours, exporterPdf } = useEtude();
  if (exportPdfEnCours === document.id) {
    return <LoadingSpinner label="Export du PDF…" size="extra-small" />;
  }
  if (document.lien_pdf !== null) {
    return <LienPdf document={document} libelle="PDF" />;
  }
  // ETIC Docs n'exporte que ce qu'il a produit (GEN-05) ; un seul export à la fois.
  if (document.origine === 'genere' && ecritureOuverte) {
    return (
      <LoadingButton
        variant="secondary"
        size="xs"
        disabled={exportPdfEnCours !== null}
        onClick={() => {
          exporterPdf(document.id);
        }}
      >
        Exporter
      </LoadingButton>
    );
  }
  return <Text variant="microcopy">—</Text>;
}

/**
 * Le statut du document et, sous lui, le suivi de sa signature électronique (SIG-09) : où en est
 * chaque signataire, une ligne chacun dans l'ordre de signature (« Président : signé le … »,
 * « Signataire : à signer »), le motif d'un retour en brouillon (refus, expiration, annulation)
 * et le lien du PDF signé.
 */
export function StatutEtSignature({ document }: ProprietesDocument) {
  const signature = document.signature;
  const suivi = [...(signature?.signataires ?? [])]
    .sort((a, b) => a.ordre - b.ordre)
    .map((signataire) => {
      const date =
        signataire.statut === 'signe' && signataire.horodatage !== null
          ? ` le ${formaterDate(signataire.horodatage)}`
          : '';
      return {
        ordre: signataire.ordre,
        texte: `${signataire.role_libelle} : ${signataire.statut_libelle}${date}`,
      };
    });
  // « Refusé : <motif> » — le statut de l'envoi précède son motif, rédigé par le serveur.
  const motif = signature?.motif_fin
    ? [signature.statut_libelle, signature.motif_fin]
        .filter((partie) => partie !== null && partie !== '')
        .join(' : ')
    : null;
  if (suivi.length === 0 && motif === null && !signature?.lien_pdf_signe) {
    return <StatutDocument document={document} />;
  }
  return (
    <Flex direction="column" gap="flush">
      <StatutDocument document={document} />
      {suivi.map((ligne) => (
        <Text key={ligne.ordre} variant="microcopy">
          {ligne.texte}
        </Text>
      ))}
      {motif !== null ? <Text variant="microcopy">{motif}</Text> : null}
      {signature?.lien_pdf_signe ? (
        <Link href={{ url: signature.lien_pdf_signe, external: true }}>
          PDF signé
        </Link>
      ) : null}
    </Flex>
  );
}

/**
 * Menu « … » d'un document : réexporter un PDF déjà produit, faire l'un des avenants que le
 * serveur dit possibles (`types_avenant_possibles`), envoyer en signature, relancer ou annuler un
 * envoi — les seules actions que le serveur sert (`signature.actions`) —, supprimer un document
 * que le serveur dit `supprimable` (HUB-13) ; écriture ouverte. Rien quand aucune entrée n'est
 * proposée.
 */
export function MenuDocument({ document }: ProprietesDocument) {
  const { ecritureOuverte, generationOuverte, exportPdfEnCours, exporterPdf } =
    useEtude();
  const fenetrePour = useFenetreGeneration();

  const reexport =
    document.origine === 'genere' &&
    document.lien_pdf !== null &&
    ecritureOuverte &&
    exportPdfEnCours === null;
  const avenants = generationOuverte ? document.types_avenant_possibles : [];
  // Dans l'ordre du serveur (envoyer ; relancer, annuler), qui ne dépend que de l'état.
  const signature = ecritureOuverte ? (document.signature?.actions ?? []) : [];
  const suppression = ecritureOuverte && document.supprimable;

  if (
    !reexport &&
    avenants.length === 0 &&
    signature.length === 0 &&
    !suppression
  ) {
    return null;
  }
  return (
    <Dropdown
      buttonText="…"
      buttonSize="xs"
      variant="transparent"
      testId={`menu-document-${document.id}`}
    >
      {reexport ? (
        <Dropdown.ButtonItem
          onClick={() => {
            exporterPdf(document.id);
          }}
        >
          Réexporter en PDF
        </Dropdown.ButtonItem>
      ) : null}
      {avenants.map((type) => (
        <Dropdown.ButtonItem
          key={type.id}
          overlay={fenetrePour({
            cle: `avenant-${document.id}-${type.id}`,
            titre: `${type.libelle} — ${document.nom_fichier}`,
            typesProposables: [],
            typeImpose: type.id,
            // Un avenant reprend l'intervenant de son origine, côté serveur.
            hubspotContactId: null,
            livrableId: null,
            documentParentId: document.id,
          })}
        >
          {/* Le libellé, pas « avenant » : un bon de commande rectificatif n'en est pas un. */}
          {`Faire un ${type.libelle.toLocaleLowerCase('fr-FR')}`}
        </Dropdown.ButtonItem>
      ))}
      {signature.map((action) => (
        <Dropdown.ButtonItem
          key={action}
          testId={`signature-${action}-${document.id}`}
          overlay={<FenetreSignature action={action} document={document} />}
        >
          {LIBELLES_SIGNATURE[action].entree}
        </Dropdown.ButtonItem>
      ))}
      {suppression ? (
        <Dropdown.ButtonItem
          testId={`suppression-${document.id}`}
          overlay={<FenetreSuppression document={document} />}
        >
          Supprimer
        </Dropdown.ButtonItem>
      ) : null}
    </Dropdown>
  );
}

/**
 * Le code affiché, précédé de « ↳ » pour un avenant rangé sous son origine ; avec `lien`, le
 * code porte le lien Drive du document.
 */
function CodeDocument({
  ligne,
  lien = false,
}: {
  ligne: LigneDocument<DocumentCarte>;
  lien?: boolean;
}) {
  const code = codeAffiche(ligne.document);
  if (!lien) {
    return <Text>{ligne.sousSonOrigine ? `↳ ${code}` : code}</Text>;
  }
  const lienCode = <LienDocument document={ligne.document} texte={code} />;
  return ligne.sousSonOrigine ? (
    <Flex direction="row" gap="extra-small" align="center">
      <Text inline>↳</Text>
      {lienCode}
    </Flex>
  ) : (
    lienCode
  );
}

interface ProprietesTableauDocuments {
  documents: DocumentCarte[];
  /**
   * Colonne du menu « … » ; vraie par défaut. La trésorerie, que Pennylane produit (§6.5), n'en
   * a pas : aucune de ses lignes n'aurait de menu.
   */
  colonneMenu?: boolean;
  /** Rendu à la place du tableau quand la liste est vide. */
  vide: ReactNode;
  testId?: string;
}

export function TableauDocuments({
  documents,
  colonneMenu = true,
  vide,
  testId,
}: ProprietesTableauDocuments) {
  const lignes = useMemo(() => ordonnerAvecAvenants(documents), [documents]);
  if (documents.length === 0) {
    return <>{vide}</>;
  }
  return (
    <Table bordered={false} density="condensed" testId={testId}>
      <TableHead>
        <TableRow>
          <TableHeader width="min">Type</TableHeader>
          <TableHeader width="max">Document</TableHeader>
          <TableHeader width="min">Statut</TableHeader>
          <TableHeader width="min">PDF</TableHeader>
          {colonneMenu ? <TableHeader width="min"> </TableHeader> : null}
        </TableRow>
      </TableHead>
      <TableBody>
        {lignes.map((ligne) => (
          <TableRow key={ligne.document.id}>
            <TableCell width="min">
              <CodeDocument ligne={ligne} />
            </TableCell>
            <TableCell width="max">
              <LienDocument
                document={ligne.document}
                texte={ligne.document.nom_fichier}
              />
            </TableCell>
            <TableCell width="min">
              <StatutEtSignature document={ligne.document} />
            </TableCell>
            <TableCell width="min">
              <CellulePdf document={ligne.document} />
            </TableCell>
            {colonneMenu ? (
              <TableCell width="min">
                <MenuDocument document={ligne.document} />
              </TableCell>
            ) : null}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

/** Les documents d'un intervenant, une ligne chacun, dans une cellule de son tableau. */
export function DocumentsCompacts({
  documents,
}: {
  documents: DocumentCarte[];
}) {
  const lignes = useMemo(() => ordonnerAvecAvenants(documents), [documents]);
  if (lignes.length === 0) {
    return <Text variant="microcopy">—</Text>;
  }
  return (
    <Flex direction="column" gap="extra-small">
      {lignes.map((ligne) => (
        <Flex
          key={ligne.document.id}
          direction="row"
          gap="small"
          align="center"
          wrap="wrap"
        >
          {/* Le code seul, en lien vers le Drive : le nom du fichier élargissait la colonne. */}
          <CodeDocument ligne={ligne} lien />
          <StatutEtSignature document={ligne.document} />
          <CellulePdf document={ligne.document} />
          <MenuDocument document={ligne.document} />
        </Flex>
      ))}
    </Flex>
  );
}
