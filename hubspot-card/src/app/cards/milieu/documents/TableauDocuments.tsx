/**
 * Documents de la carte d'étude (HUB-01, HUB-02, HUB-10, HUB-13, §15.14) : un `Table` à une
 * colonne par information — Type, Document, Statut, PDF — et, en bout de ligne, un menu « … »
 * qui porte les actions secondaires (réexporter, faire un avenant, envoyer en signature,
 * relancer ou annuler l'envoi, supprimer). Les avenants sont rangés sous leur origine. Sous le
 * statut, le suivi de la signature électronique (SIG-09).
 *
 * Les documents d'un intervenant tiennent chacun sur une ligne de la colonne Documents de son
 * tableau (`DocumentsCompacts`) : le code du type porte le lien Drive, le statut se réduit à sa
 * pastille (le détail en infobulle) et toutes les actions, premier export compris, sont dans le
 * menu « … ». Le statut, le lien Drive et celui du PDF sont ceux de l'aperçu de la barre latérale
 * (`components/CellulesDocument.tsx`, `LienPdf.tsx`).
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
  PastilleStatut,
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

/** ETIC Docs n'exporte que ce qu'il a produit (GEN-05), et seulement s'il n'a pas de PDF. */
function premierExportPossible(
  document: DocumentCarte,
  ecritureOuverte: boolean,
): boolean {
  return (
    document.origine === 'genere' &&
    document.lien_pdf === null &&
    ecritureOuverte
  );
}

function ExportPdfEnCours() {
  return <LoadingSpinner label="Export du PDF…" size="extra-small" />;
}

function LienPdfSigne({ document }: ProprietesDocument) {
  const lien = document.signature?.lien_pdf_signe;
  return lien ? (
    <Link href={{ url: lien, external: true }}>PDF signé</Link>
  ) : null;
}

/** Le PDF du document : son lien, son export s'il n'existe pas encore, ou rien. */
function CellulePdf({ document }: ProprietesDocument) {
  const { ecritureOuverte, exportPdfEnCours, exporterPdf } = useEtude();
  if (exportPdfEnCours === document.id) {
    return <ExportPdfEnCours />;
  }
  if (document.lien_pdf !== null) {
    return <LienPdf document={document} libelle="PDF" />;
  }
  // Un seul export à la fois : les autres attendent, grisés.
  if (premierExportPossible(document, ecritureOuverte)) {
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
function StatutEtSignature({ document }: ProprietesDocument) {
  const { suivi, motif } = suiviSignature(document);
  if (
    suivi.length === 0 &&
    motif === null &&
    !document.signature?.lien_pdf_signe
  ) {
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
      <LienPdfSigne document={document} />
    </Flex>
  );
}

/** Le statut entier sur une ligne, pour l'infobulle de la pastille : libellé, suivi, motif. */
function statutEntier(document: DocumentCarte): string {
  const { suivi, motif } = suiviSignature(document);
  return [
    document.statut_libelle,
    ...suivi.map((ligne) => ligne.texte),
    ...(motif !== null ? [motif] : []),
  ].join(' · ');
}

/** Le suivi de la signature d'un document : une ligne par signataire, et le motif de sa fin. */
function suiviSignature(document: DocumentCarte): {
  suivi: { ordre: number; texte: string }[];
  motif: string | null;
} {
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
  return { suivi, motif };
}

/**
 * Menu « … » d'un document : réexporter un PDF déjà produit, faire l'un des avenants que le
 * serveur dit possibles (`types_avenant_possibles`), envoyer en signature, relancer ou annuler un
 * envoi — les seules actions que le serveur sert (`signature.actions`) —, supprimer un document
 * que le serveur dit `supprimable` (HUB-13) ; écriture ouverte. Avec `exportPdf`, il porte aussi
 * le premier export, là où aucune colonne PDF ne le propose. Rien quand aucune entrée n'est
 * proposée.
 */
export function MenuDocument({
  document,
  exportPdf = false,
}: ProprietesDocument & { exportPdf?: boolean }) {
  const { ecritureOuverte, generationOuverte, exportPdfEnCours, exporterPdf } =
    useEtude();
  const fenetrePour = useFenetreGeneration();

  const premierExport =
    exportPdf &&
    premierExportPossible(document, ecritureOuverte) &&
    exportPdfEnCours === null;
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
    !premierExport &&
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
      {premierExport ? (
        <Dropdown.ButtonItem
          testId={`export-${document.id}`}
          onClick={() => {
            exporterPdf(document.id);
          }}
        >
          Exporter en PDF
        </Dropdown.ButtonItem>
      ) : null}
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

/**
 * Un document d'intervenant sur une seule ligne, pour ne pas étirer celle de son tableau : son
 * code en lien Drive, la pastille de son statut, ses PDF en liens, et toutes ses actions — export
 * compris — dans son menu « … ».
 */
function LigneDocumentCompacte({
  ligne,
}: {
  ligne: LigneDocument<DocumentCarte>;
}) {
  const { exportPdfEnCours } = useEtude();
  const document = ligne.document;
  return (
    <Flex direction="row" gap="small" align="center">
      <CodeDocument ligne={ligne} lien />
      <PastilleStatut document={document} infobulle={statutEntier(document)} />
      {/* Pendant un (ré)export, pas de lien vers le PDF qu'il remplace. */}
      {exportPdfEnCours === document.id ? (
        <ExportPdfEnCours />
      ) : (
        <LienPdf document={document} libelle="PDF" />
      )}
      <LienPdfSigne document={document} />
      <MenuDocument document={document} exportPdf />
    </Flex>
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
        <LigneDocumentCompacte key={ligne.document.id} ligne={ligne} />
      ))}
    </Flex>
  );
}
