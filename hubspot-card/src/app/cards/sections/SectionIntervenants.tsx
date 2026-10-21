/**
 * HUB-03 — « Gestion intervenants ».
 *
 * Affiche les intervenants de l'étude, chacun avec un lien vers sa fiche contact HubSpot, ses
 * **JEH** et ses **documents rattachés** (RM, RMAV — MET-16). Le serveur sert la section déjà
 * assemblée : la carte ne recoupe ni le JSON d'étude ni la liste des documents.
 *
 * **Chaque intervenant est nommé** (HUB-03) : le JSON d'étude ne porte que l'identifiant de
 * contact, et le serveur lit prénom et nom dans HubSpot au moment de servir la carte, sans les
 * stocker (MET-18). HubSpot muet, l'intervenant est désigné par son identifiant. Un JSON non
 * conforme ne vide pas la section pour autant : le serveur n'en sert que les intervenants dont
 * l'identifiant est lisible.
 *
 * **JEH absents ≠ défaut.** Ils viennent de l'analyse du phasage technique : tant qu'aucun
 * phasage n'est appliqué, aucun intervenant n'en porte, et la carte n'affiche alors rien à cet
 * endroit — un « 0 JEH » se lirait comme une répartition connue et nulle.
 *
 * **HUB-09** ajoute, sur la ligne de chaque intervenant, la création d'un document pré-rempli (RM)
 * pour cette personne, et **HUB-10** l'export PDF de chaque document généré. L'RMAV, avenant du RM
 * (§15.14), se range sous ce RM et ne se crée que depuis lui, une fois signé.
 *
 * **GEN-08** place dans l'emplacement d'actions de la section la fenêtre « Rétribution » : le taux
 * de chaque intervenant, réglé comme les frais le sont dans « Documents d'étude ». Le RM l'imprime
 * mais ne le règle pas — sans taux, sa génération renvoie ici.
 *
 * Ce sont des écritures (§7.1) : un utilisateur `eticdocs.read` voit la même section **sans
 * aucune action** — les intervenants, leurs JEH, leurs documents et le lien d'un PDF déjà produit.
 * Une incohérence ouverte retire les actions de la même façon (§5.1.1).
 */

import {
  Divider,
  Flex,
  Link,
  StatusTag,
  Tag,
  Text,
} from '@hubspot/ui-extensions';
import { useMemo } from 'react';

import {
  CIBLE_INTERVENANT,
  type ContexteCarte,
  type IntervenantCarte,
  type TypeGenerable,
} from '../api/types.ts';
import { ordonnerAvecAvenants, type LigneDocument } from '../avenants.ts';
import { EtatVideSection } from '../components/EtatVideSection.tsx';
import { IdentiteDocument } from '../components/ListeDocuments.tsx';
import { SectionCarte } from '../components/SectionCarte.tsx';
import { ActionGeneration } from '../components/generation/ActionGeneration.tsx';
import {
  useContexteAvenant,
  type ContexteAvenant,
} from '../components/generation/ActionAvenant.tsx';
import { ActionRetribution } from '../components/retribution/ActionRetribution.tsx';
import { lienFicheContact } from '../config.ts';
import { nomIntervenant, varianteStatut } from '../format.ts';

interface ProprietesSectionIntervenants {
  intervenants: IntervenantCarte[];
  /** Identifiant du portail HubSpot, nécessaire au lien vers la fiche contact. */
  portalId: number;
  /**
   * AUTH-06 et §5.1.1 — le compte détient `eticdocs.write` et aucune incohérence n'est ouverte :
   * la rétribution (GEN-08) et l'export PDF (HUB-10) sont alors proposés.
   */
  peutEcrire: boolean;
  /**
   * Les fenêtres de génération s'ouvrent (`useCarte.generationOuverte`) : un phasage incohérent
   * les laisse ouvertes, leur aperçu dit la génération refusée (MET-10, GEN-17) : création d'un
   * document intervenant (HUB-09) et RMAV.
   */
  generationOuverte: boolean;
  /** Transaction affichée : la génération ne connaît que HubSpot (HUB-09). */
  hubspotDealId: string;
  /** Types générables servis avec le contexte ; seuls ceux qui ont l'intervenant pour cible sont ici. */
  typesGenerables: TypeGenerable[];
  /** Applique le contexte rendu par une génération : l'entrée apparaît sous son intervenant. */
  onContexte: (contexte: ContexteCarte) => void;
  /** Relit le contexte après un refus pour incohérence (MET-10). */
  onRafraichirContexte: () => void;
  /** Noms des intervenants, pour nommer chaque taux de la fenêtre « Rétribution » (GEN-08). */
  nomsIntervenants: ReadonlyMap<string, string>;
  /** HUB-10 — export PDF d'un document intervenant généré (GEN-05). */
  onExporterPdf: (documentId: number) => void;
  exportPdfEnCours: number | null;
}

/**
 * Un document rattaché à un intervenant : nom, type et statut, avec son lien Drive (INT-04).
 *
 * Rendu en ligne plutôt qu'avec le tableau de `ListeDocuments` : celui-ci porte un en-tête de
 * colonnes, qui se répéterait sous chaque intervenant dans une barre latérale déjà étroite.
 */
function LigneDocumentIntervenant({
  ligne,
  onExporterPdf,
  exportPdfEnCours,
  avenant,
}: {
  ligne: LigneDocument;
  onExporterPdf?: (documentId: number) => void;
  exportPdfEnCours: number | null;
  avenant?: ContexteAvenant;
}) {
  return (
    <Flex
      direction="row"
      justify="between"
      align="center"
      gap="small"
      wrap="wrap"
    >
      {/* HUB-10 — le PDF s'ouvre, ou s'exporte, à côté du document ; l'RMAV part du RM signé. */}
      <IdentiteDocument
        ligne={ligne}
        onExporterPdf={onExporterPdf}
        exportPdfEnCours={exportPdfEnCours}
        avenant={avenant}
      />
      <StatusTag variant={varianteStatut(ligne.document.statut)} hollow>
        {ligne.document.statut_libelle}
      </StatusTag>
    </Flex>
  );
}

export function SectionIntervenants({
  intervenants,
  portalId,
  peutEcrire,
  generationOuverte,
  hubspotDealId,
  typesGenerables,
  onContexte,
  onRafraichirContexte,
  nomsIntervenants,
  onExporterPdf,
  exportPdfEnCours,
}: ProprietesSectionIntervenants) {
  /*
   * HUB-09 — un document intervenant se génère **pour un intervenant** : l'action vit sur la
   * ligne de l'intervenant, c'est là que le choix se fait, sans le redemander. L'emplacement
   * d'actions de la section (§7.1) porte, lui, ce qui vaut pour tous : la rétribution (GEN-08).
   */
  const typesProposables = typesGenerables.filter(
    (type) => type.cible === CIBLE_INTERVENANT,
  );
  // Aucun type intervenant non archivé doté d'un template : aucune action sur les lignes.
  const peutCreer = generationOuverte && typesProposables.length > 0;
  // §15.14 — un RMAV ne se crée que depuis le RM signé qu'il complète, sur la ligne de ce RM.
  const avenant = useContexteAvenant(generationOuverte, {
    hubspotDealId,
    onContexte,
    onRafraichirContexte,
  });
  // Une liste ordonnée par intervenant, recalculée seulement quand les intervenants changent.
  const lignesParIntervenant = useMemo(
    () =>
      new Map(
        intervenants.map((intervenant) => [
          intervenant.hubspot_contact_id,
          ordonnerAvecAvenants(intervenant.documents),
        ]),
      ),
    [intervenants],
  );

  return (
    <SectionCarte
      titre="Gestion intervenants"
      /* Sans intervenant, il n'y a aucun taux à fixer : pas de bouton. */
      actions={
        peutEcrire && intervenants.length > 0 ? (
          <ActionRetribution
            hubspotDealId={hubspotDealId}
            portalId={portalId}
            nomsIntervenants={nomsIntervenants}
            onRafraichirContexte={onRafraichirContexte}
          />
        ) : undefined
      }
    >
      {intervenants.length === 0 ? (
        <EtatVideSection
          image="contacts"
          message="Aucun intervenant sur cette étude. Rafraîchissez la synchro pour récupérer les contacts associés à la transaction."
        />
      ) : (
        <Flex direction="column" gap="small">
          {intervenants.map((intervenant, rang) => {
            const nom = nomIntervenant(
              intervenant.nom,
              intervenant.hubspot_contact_id,
            );
            return (
              <Flex
                key={intervenant.hubspot_contact_id}
                direction="column"
                gap="extra-small"
              >
                {rang > 0 ? <Divider size="extra-small" /> : null}

                <Flex direction="row" gap="small" align="center" wrap="wrap">
                  <Link
                    href={{
                      url: lienFicheContact(
                        portalId,
                        intervenant.hubspot_contact_id,
                      ),
                      external: true,
                    }}
                  >
                    {nom}
                  </Link>
                  {/* Pas de JEH connus : rien. Voir l'en-tête de ce fichier. */}
                  {intervenant.nb_jeh === null ? null : (
                    <Tag inline>{intervenant.nb_jeh} JEH</Tag>
                  )}
                  {/* HUB-09 — la création part de la ligne de l'intervenant concerné. */}
                  {peutCreer ? (
                    <ActionGeneration
                      hubspotDealId={hubspotDealId}
                      hubspotContactId={intervenant.hubspot_contact_id}
                      typesProposables={typesProposables}
                      idFenetre={`etic-docs-generation-intervenant-${intervenant.hubspot_contact_id}`}
                      titreFenetre={`Créer un document pour ${nom}`}
                      libelleBouton="Créer un document"
                      nomsIntervenants={nomsIntervenants}
                      onContexte={onContexte}
                      onRafraichirContexte={onRafraichirContexte}
                    />
                  ) : null}
                </Flex>

                {intervenant.documents.length === 0 ? (
                  <Text variant="microcopy">
                    Aucun document pour cet intervenant.
                  </Text>
                ) : (
                  (
                    lignesParIntervenant.get(intervenant.hubspot_contact_id) ??
                    []
                  ).map((ligne) => (
                    <LigneDocumentIntervenant
                      key={ligne.document.id}
                      ligne={ligne}
                      onExporterPdf={peutEcrire ? onExporterPdf : undefined}
                      exportPdfEnCours={exportPdfEnCours}
                      avenant={avenant}
                    />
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
