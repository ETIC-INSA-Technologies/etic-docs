/**
 * Section « Livrables » — les documents de livrable (le PVFR), rangés sous leur livrable.
 *
 * Une ligne par livrable du JSON d'étude, dans son ordre : son numéro (L1, L2…), son nom, ses
 * documents et, pour qui peut écrire, l'action de générer un document pour **ce** livrable — le
 * livrable est celui de la ligne, la fenêtre ne le redemande pas. Le serveur sert la section déjà
 * assemblée : la carte ne recoupe ni le JSON ni la liste des documents.
 *
 * Un livrable que des documents désignent encore mais que le JSON ne porte plus arrive en fin de
 * liste, sans numéro ni nom : ses documents restent visibles, mais aucune génération n'y est
 * proposée — elle serait refusée tant que le document n'est pas rattaché à un autre livrable
 * (depuis l'admin) ou que le livrable n'est pas rétabli.
 *
 * Écritures (§7.1) : un `eticdocs.read` voit la section sans action, comme une incohérence
 * bloquante ouverte la lui retire — sauf un phasage incohérent, qui laisse la génération
 * ouverte : son aperçu dit pourquoi elle est refusée (MET-10, GEN-17).
 */

import { Divider, Flex, StatusTag, Tag, Text } from '@hubspot/ui-extensions';

import {
  CIBLE_LIVRABLE,
  type ContexteCarte,
  type LivrableCarte,
  type TypeGenerable,
} from '../api/types.ts';
import { ordonnerAvecAvenants } from '../avenants.ts';
import { EtatVideSection } from '../components/EtatVideSection.tsx';
import { IdentiteDocument } from '../components/ListeDocuments.tsx';
import { SectionCarte } from '../components/SectionCarte.tsx';
import { ActionGeneration } from '../components/generation/ActionGeneration.tsx';
import { varianteStatut } from '../format.ts';
import { titreLivrable } from '../livrables.ts';

interface ProprietesSectionLivrables {
  livrables: LivrableCarte[];
  /** Le compte peut écrire et aucune incohérence bloquante n'est ouverte. */
  peutEcrire: boolean;
  /** Les fenêtres de génération s'ouvrent (`useCarte.generationOuverte`, MET-10, GEN-17). */
  generationOuverte: boolean;
  hubspotDealId: string;
  /** Types générables servis avec le contexte ; seuls ceux qui désignent un livrable sont ici. */
  typesGenerables: TypeGenerable[];
  onContexte: (contexte: ContexteCarte) => void;
  onRafraichirContexte: () => void;
  /** Noms des intervenants, pour une demande d'intervenant que l'aperçu poserait (MET-16). */
  nomsIntervenants: ReadonlyMap<string, string>;
  onExporterPdf: (documentId: number) => void;
  exportPdfEnCours: number | null;
}

export function SectionLivrables({
  livrables,
  peutEcrire,
  generationOuverte,
  hubspotDealId,
  typesGenerables,
  onContexte,
  onRafraichirContexte,
  nomsIntervenants,
  onExporterPdf,
  exportPdfEnCours,
}: ProprietesSectionLivrables) {
  const typesProposables = typesGenerables.filter(
    (type) => type.cible === CIBLE_LIVRABLE,
  );
  const peutCreer = generationOuverte && typesProposables.length > 0;

  return (
    <SectionCarte titre="Livrables">
      {livrables.length === 0 ? (
        <EtatVideSection
          image="task"
          message="Aucun livrable sur cette étude. Ils viennent du phasage technique."
        />
      ) : (
        <Flex direction="column" gap="small">
          {livrables.map((livrable, rang) => {
            const titre = titreLivrable(livrable);
            return (
              <Flex key={livrable.id} direction="column" gap="extra-small">
                {rang > 0 ? <Divider size="extra-small" /> : null}

                <Flex direction="row" gap="small" align="center" wrap="wrap">
                  <Text format={{ fontWeight: 'demibold' }}>{titre}</Text>
                  {livrable.numero === null ? (
                    <Tag inline variant="warning">
                      À rattacher
                    </Tag>
                  ) : null}
                  {peutCreer && livrable.numero !== null ? (
                    <ActionGeneration
                      hubspotDealId={hubspotDealId}
                      hubspotContactId={null}
                      livrableId={livrable.id}
                      typesProposables={typesProposables}
                      idFenetre={`etic-docs-generation-livrable-${livrable.id}`}
                      titreFenetre={`Créer un document pour ${titre}`}
                      libelleBouton="Créer un document"
                      nomsIntervenants={nomsIntervenants}
                      onContexte={onContexte}
                      onRafraichirContexte={onRafraichirContexte}
                    />
                  ) : null}
                </Flex>

                {livrable.documents.length === 0 ? (
                  <Text variant="microcopy">
                    Aucun document pour ce livrable.
                  </Text>
                ) : (
                  ordonnerAvecAvenants(livrable.documents).map((ligne) => (
                    <Flex
                      key={ligne.document.id}
                      direction="row"
                      justify="between"
                      align="center"
                      gap="small"
                      wrap="wrap"
                    >
                      <IdentiteDocument
                        ligne={ligne}
                        onExporterPdf={peutEcrire ? onExporterPdf : undefined}
                        exportPdfEnCours={exportPdfEnCours}
                      />
                      <StatusTag
                        variant={varianteStatut(ligne.document.statut)}
                        hollow
                      >
                        {ligne.document.statut_libelle}
                      </StatusTag>
                    </Flex>
                  ))
                )}
              </Flex>
            );
          })}
        </Flex>
      )}
    </SectionCarte>
  );
}
