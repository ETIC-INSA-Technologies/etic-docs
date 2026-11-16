/**
 * Onglet « Documents » de la carte d'étude (HUB-01, HUB-08, HUB-10, MET-20) : les documents
 * commerciaux, contractuels et autres de l'étude, puis les livrables et leurs PV de recette. Le
 * document d'un livrable retiré du phasage (orphelin) s'y rattache à un autre livrable.
 *
 * Un document intervenant vit dans l'onglet Intervenants (HUB-03), un document de trésorerie dans
 * l'onglet Trésorerie (HUB-02). Le phasage technique n'est pas un document (§15.11) : il a son
 * onglet.
 */

import {
  Divider,
  Flex,
  Link,
  LoadingButton,
  Select,
  Tag,
  Text,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import type { ErreurApi } from '../../api/client.ts';
import {
  CIBLE_ETUDE,
  CIBLE_LIVRABLE,
  type DocumentCarte,
  type LivrableCarte,
} from '../../api/types.ts';
import { AvisDocumentsTronques } from '../../components/AvisDocumentsTronques.tsx';
import { AlerteErreur } from '../../components/erreurs.tsx';
import { EtatVide } from '../../components/EtatVide.tsx';
import { ESPACE_ENTRE_SECTIONS, Section } from '../../components/Section.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import { titreLivrable } from '../../livrables.ts';
import { AlerteExport } from '../Communs.tsx';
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

/**
 * MET-20 — rattache les documents d'un livrable retiré du phasage à un livrable de l'étude. Ne
 * sont proposés que les livrables sans document de mêmes types : un livrable n'a qu'un document
 * par type (le serveur en reste juge). Les documents partent ensemble, tout ou rien ; un refus
 * s'affiche ici.
 */
function RattachementOrphelin({
  orphelin,
  livrables,
}: {
  orphelin: LivrableCarte;
  livrables: LivrableCarte[];
}) {
  const { rattacherLivrable } = useEtude();
  const [choisi, setCible] = useState<string | null>(null);
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  const types = new Set(
    orphelin.documents.map((document) => document.type_code),
  );
  const libres = livrables.filter(
    (livrable) =>
      livrable.numero !== null &&
      !livrable.documents.some((document) => types.has(document.type_code)),
  );
  // Un livrable choisi qui n'est plus libre (pourvu entre-temps) n'est plus choisi.
  const cible = libres.some((livrable) => livrable.id === choisi)
    ? choisi
    : null;
  if (libres.length === 0) {
    return (
      <Text variant="microcopy">
        Chaque livrable a déjà un document de ce type.
      </Text>
    );
  }
  const rattacher = async (livrableId: string) => {
    setEnCours(true);
    setErreur(
      await rattacherLivrable(
        orphelin.documents.map((document) => document.id),
        livrableId,
      ),
    );
    setEnCours(false);
  };
  return (
    <Flex direction="column" gap="extra-small">
      <Flex direction="row" gap="small" align="end" wrap="wrap">
        <Select
          label="Rattacher à"
          name={`rattacher-${orphelin.id}`}
          placeholder="Choisir un livrable"
          value={cible ?? undefined}
          readOnly={enCours}
          options={libres.map((livrable) => ({
            label: titreLivrable(livrable),
            value: livrable.id,
          }))}
          onChange={(valeur) => {
            setCible(String(valeur));
          }}
        />
        <LoadingButton
          size="sm"
          variant="secondary"
          testId={`rattacher-${orphelin.id}`}
          loading={enCours}
          disabled={cible === null}
          onClick={() => {
            if (cible !== null) void rattacher(cible);
          }}
        >
          Rattacher
        </LoadingButton>
      </Flex>
      {erreur ? <AlerteErreur erreur={erreur} /> : null}
    </Flex>
  );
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
  const { typesPour, lienAdmin, synchroOuverte } = useEtude();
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
              {/* Aucune incohérence ne ferme le rattachement : il ne passe pas par MET-10. */}
              {livrable.numero === null && synchroOuverte ? (
                <RattachementOrphelin
                  orphelin={livrable}
                  livrables={livrables}
                />
              ) : null}
            </Flex>
          ))
        )}
      </Section>
    </Flex>
  );
}
