/**
 * Onglet « Documents » de la carte d'étude (HUB-01, HUB-08, HUB-10, MET-20) : les documents
 * commerciaux, contractuels et autres de l'étude, puis les livrables et leurs PV de recette.
 *
 * Un document intervenant vit dans l'onglet Intervenants (HUB-03), un document de trésorerie dans
 * l'onglet Trésorerie (HUB-02). Le phasage technique n'est pas un document (§15.11) : il a son
 * onglet.
 */

import { Divider, Flex, Link, Tag, Text } from '@hubspot/ui-extensions';

import {
  CIBLE_ETUDE,
  CIBLE_LIVRABLE,
  type DocumentCarte,
  type LivrableCarte,
} from '../../api/types.ts';
import { AvisDocumentsTronques } from '../../components/AvisDocumentsTronques.tsx';
import { EtatVide } from '../../components/EtatVide.tsx';
import { ESPACE_ENTRE_SECTIONS, Section } from '../../components/Section.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import { titreLivrable } from '../../livrables.ts';
import { AlerteExport, LienAdmin } from '../Communs.tsx';
import { TableauDocuments } from '../documents/TableauDocuments.tsx';
import { BoutonNouveauDocument } from '../generation/FenetreUnique.tsx';

interface ProprietesOngletDocuments {
  documents: DocumentCarte[];
  livrables: LivrableCarte[];
  /** Le serveur n'a servi que les documents les plus récents ; `null` : liste complète. */
  tronques: { affiches: number; total: number } | null;
  /** Dossier Drive de l'étude (INT-03) ; `null` tant qu'il n'existe pas ou n'est pas lu. */
  lienDossierDrive: string | null;
}

function BlocLivrable({ livrable }: { livrable: LivrableCarte }) {
  const { typesPour } = useEtude();
  const titre = titreLivrable(livrable);
  // Un livrable retiré du phasage garde ses documents, sans génération.
  const types = livrable.numero !== null ? typesPour(CIBLE_LIVRABLE) : [];
  return (
    <Flex direction="column" gap="extra-small">
      <Flex direction="row" justify="between" align="center" wrap="wrap">
        <Flex direction="row" gap="small" align="center" wrap="wrap">
          <Text format={{ fontWeight: 'demibold' }}>{titre}</Text>
          {livrable.numero === null ? (
            <Tag inline variant="warning">
              À rattacher
            </Tag>
          ) : null}
          {/* Le rattachement se fait dans l'admin : un compte `manage` y va d'ici. */}
          {livrable.numero === null ? <LienAdmin /> : null}
        </Flex>
        <BoutonNouveauDocument
          types={types}
          testId={`nouveau-livrable-${livrable.id}`}
          cible={{
            cle: `livrable-${livrable.id}`,
            pour: titre,
            hubspotContactId: null,
            livrableId: livrable.id,
            documentParentId: null,
          }}
        />
      </Flex>
      <TableauDocuments
        documents={livrable.documents}
        vide={<Text variant="microcopy">Aucun document pour ce livrable.</Text>}
      />
    </Flex>
  );
}

export function OngletDocuments({
  documents,
  livrables,
  tronques,
  lienDossierDrive,
}: ProprietesOngletDocuments) {
  const { typesPour, lienAdmin } = useEtude();
  // Un document intervenant se crée sur la ligne de son intervenant, un PV sur son livrable.
  const typesEtude = typesPour(CIBLE_ETUDE);

  return (
    <Flex direction="column" gap={ESPACE_ENTRE_SECTIONS}>
      {/* Emplacement d'actions de l'onglet (§7.1). */}
      {typesEtude.length > 0 || lienDossierDrive !== null ? (
        <Flex direction="row" gap="small" align="center" wrap="wrap">
          {typesEtude.length > 0 ? (
            <BoutonNouveauDocument
              types={typesEtude}
              testId="nouveau-document-etude"
              cible={{
                cle: 'etude',
                hubspotContactId: null,
                livrableId: null,
                documentParentId: null,
              }}
            />
          ) : null}
          {lienDossierDrive !== null ? (
            <Link
              href={{ url: lienDossierDrive, external: true }}
              testId="dossier-drive"
            >
              Ouvrir le dossier Drive
            </Link>
          ) : null}
        </Flex>
      ) : null}

      <AlerteExport onglet="documents" />

      {tronques ? (
        <AvisDocumentsTronques
          affiches={tronques.affiches}
          total={tronques.total}
          lienAdmin={lienAdmin}
        />
      ) : null}

      {/* Deux sections de même rang, chacune sous son titre : les documents, les livrables. */}
      <Section titre="Documents de l’étude">
        <TableauDocuments
          documents={documents}
          testId="documents-etude"
          vide={
            <EtatVide
              image="electronicSignature"
              message="Aucun document d’étude pour le moment."
            />
          }
        />
      </Section>

      <Divider distance="flush" />

      <Section titre="Livrables">
        {livrables.length === 0 ? (
          <EtatVide image="task" message="Aucun livrable sur cette étude." />
        ) : (
          livrables.map((livrable, rang) => (
            <Flex key={livrable.id} direction="column" gap="small">
              {rang > 0 ? <Divider size="extra-small" /> : null}
              <BlocLivrable livrable={livrable} />
            </Flex>
          ))
        )}
      </Section>
    </Flex>
  );
}
