/**
 * Création d'un document pré-rempli depuis la carte : **HUB-08** dans « Documents d'étude » et
 * **HUB-09** dans « Gestion intervenants » — même parcours, un seul composant, l'intervenant en
 * plus.
 *
 * Le parcours, de bout en bout, dans une barre latérale de quelques centaines de pixels :
 *
 * 1. un bouton dans l'emplacement d'actions de la section (§7.1) ouvre une **fenêtre** (`Modal` du
 *    SDK) : la liste des types, les données manquantes, la rétribution et la confirmation ne
 *    tiennent pas dans la colonne sans repousser les documents hors de l'écran ;
 * 2. le choix du type **simule** aussitôt (GEN-04, GEN-06, GEN-08) : la fenêtre dit ce que la
 *    génération ferait avant qu'on la lance. Un utilisateur ne découvre jamais un refus après
 *    avoir cliqué sur « Générer » ;
 * 3. ce qui manque s'affiche avec l'endroit où le corriger, et « Revérifier » recontrôle après
 *    correction dans HubSpot, sans rien générer ;
 * 4. pour une proposition commerciale, la fenêtre de rétribution fixe les taux (GEN-08) ;
 * 5. si un document de ce type existe déjà, la fenêtre annonce l'issue et, s'il est envoyé ou
 *    signé, **suggère l'avenant avant** de proposer de passer outre (GEN-06) ;
 * 6. « Générer » crée le document (GEN-03) et referme la fenêtre : la réponse est le contexte
 *    complet de la carte, appliqué tel quel — la nouvelle entrée apparaît dans sa section, ou sous
 *    son intervenant, au statut brouillon.
 *
 * **Ce que voit un `eticdocs.read`** : rien de tout cela. Les quatre routes de génération sont des
 * écritures (§7.1) et répondent `403` à un lecteur ; le bouton n'est donc pas rendu. Une
 * incohérence ouverte le retire aussi, la consultation restant entière (§5.1.1).
 */

import {
  Button,
  Flex,
  LoadingButton,
  LoadingSpinner,
  Modal,
  ModalBody,
  ModalFooter,
  Select,
  Text,
} from '@hubspot/ui-extensions';

import type { ContexteCarte, TypeGenerable } from '../../api/types.ts';
import { useGeneration } from '../../hooks/useGeneration.ts';
import { AlerteErreur } from '../erreurs.tsx';
import { ConfirmationRegeneration } from './ConfirmationRegeneration.tsx';
import { DonneesManquantes } from './DonneesManquantes.tsx';
import { FenetreRetributionCarte } from './FenetreRetributionCarte.tsx';

interface ProprietesActionGeneration {
  hubspotDealId: string;
  /**
   * Intervenant du document (HUB-09, MET-16) ; `null` pour un document d'étude (HUB-08). Il vient
   * de la ligne d'où part l'action : le choix est fait, il n'est pas redemandé.
   */
  hubspotContactId: string | null;
  /**
   * Types que **cette** section propose : actifs, dotés d'un template et de la bonne famille. La
   * liste est filtrée par l'appelant, qui sait quelle section il est.
   */
  typesProposables: TypeGenerable[];
  /** Identifiant unique de la fenêtre : une par section, une par intervenant. */
  idFenetre: string;
  titreFenetre: string;
  libelleBouton: string;
  /** Identifiant du portail, pour les liens vers les fiches contact de la rétribution. */
  portalId: number;
  /** Noms des intervenants lus dans HubSpot, pour nommer chaque taux de la rétribution. */
  nomsIntervenants: ReadonlyMap<string, string>;
  onContexte: (contexte: ContexteCarte) => void;
  /** Relit le contexte de la carte : appelée à la fermeture après un refus pour incohérence. */
  onRafraichirContexte: () => void;
}

export function ActionGeneration({
  hubspotDealId,
  hubspotContactId,
  typesProposables,
  idFenetre,
  titreFenetre,
  libelleBouton,
  portalId,
  nomsIntervenants,
  onContexte,
  onRafraichirContexte,
}: ProprietesActionGeneration) {
  const generation = useGeneration(hubspotDealId, {
    hubspotContactId,
    onContexte,
  });

  // Aucun type actif doté d'un template pour cette section : il n'y a rien à proposer, et un
  // bouton ouvrant une liste vide serait un piège (GEN-03).
  if (typesProposables.length === 0) {
    return null;
  }

  const { apercu, actionEnCours } = generation;
  const occupe = actionEnCours !== null;
  const manquantes = apercu?.donnees_manquantes ?? [];
  const sourcesIndisponibles = apercu?.sources_indisponibles ?? [];

  return (
    <Button
      variant="secondary"
      size="sm"
      overlay={
        <Modal
          id={idFenetre}
          title={titreFenetre}
          // `lg` : le choix du type entraîne la simulation, les manques, la rétribution et la
          // confirmation dans la même fenêtre. En `md`, tout cela défilait.
          width="lg"
          // La fenêtre repart vierge à chaque ouverture : un aperçu vieux de dix minutes ne dit
          // plus ce que la génération ferait maintenant.
          onOpen={generation.reinitialiser}
          onClose={() => {
            // Relu à la fermeture, pas au refus : le bandeau d'incohérence retire ce bouton, et
            // avec lui la fenêtre encore ouverte qui affiche le refus.
            if (generation.refusIncoherence) {
              onRafraichirContexte();
            }
            generation.reinitialiser();
          }}
        >
          <ModalBody>
            <Flex direction="column" gap="small">
              <Select
                label="Type de document"
                name="type-document"
                placeholder="Choisir un type"
                value={generation.typeChoisiId ?? undefined}
                readOnly={occupe}
                options={typesProposables.map((type) => ({
                  label: `${type.libelle} (${type.code})`,
                  value: type.id,
                }))}
                onChange={(valeur) => {
                  generation.choisirType(Number(valeur));
                }}
              />

              {actionEnCours === 'simulation' ? (
                <LoadingSpinner
                  label="Vérification des données du document…"
                  size="extra-small"
                  showLabel
                />
              ) : null}

              {apercu ? (
                <Flex direction="column" gap="small">
                  <Flex direction="column" gap="flush">
                    <Text format={{ fontWeight: 'demibold' }}>
                      {apercu.type_libelle} ({apercu.type_code})
                    </Text>
                    <Text variant="microcopy">
                      {apercu.famille_libelle} · fichier {apercu.nom_fichier}
                    </Text>
                  </Flex>

                  {/* Codes machine côté serveur : l'écran ne les affiche pas, le journal les a. */}
                  {sourcesIndisponibles.length > 0 ? (
                    <Text variant="microcopy">
                      Une source de données n’a pas répondu : ce qui en dépend
                      peut apparaître comme manquant ci-dessous. Réessayez dans
                      quelques instants.
                    </Text>
                  ) : null}

                  <DonneesManquantes manquantes={manquantes} />

                  {manquantes.length > 0 ? (
                    <LoadingButton
                      variant="secondary"
                      size="sm"
                      disabled={occupe}
                      loading={actionEnCours === 'simulation'}
                      onClick={generation.resimuler}
                    >
                      Revérifier après correction
                    </LoadingButton>
                  ) : null}

                  {apercu.regeneration ? (
                    <ConfirmationRegeneration
                      regeneration={apercu.regeneration}
                      typesProposables={typesProposables}
                      accepte={generation.outrepasserConfirmation}
                      onChoisirType={generation.choisirType}
                      onAccepter={generation.accepterRegeneration}
                      occupe={occupe}
                    />
                  ) : null}

                  {apercu.retribution ? (
                    <FenetreRetributionCarte
                      fenetre={apercu.retribution}
                      lignes={generation.lignesRetribution}
                      tauxNonEnregistres={generation.tauxNonEnregistres}
                      actionEnCours={actionEnCours}
                      portalId={portalId}
                      nomsIntervenants={nomsIntervenants}
                      onReglerTaux={generation.reglerTaux}
                      onEnregistrer={generation.enregistrerTaux}
                    />
                  ) : null}

                  {manquantes.length === 0 ? (
                    <Text variant="microcopy">
                      Toutes les données attendues sont disponibles.
                    </Text>
                  ) : null}
                </Flex>
              ) : null}

              {/* Refus de la dernière action, sans rien effacer de la fenêtre (NFR-06). */}
              {generation.erreur ? (
                <AlerteErreur erreur={generation.erreur} />
              ) : null}
            </Flex>
          </ModalBody>
          <ModalFooter>
            <LoadingButton
              variant="primary"
              disabled={!generation.generable}
              loading={actionEnCours === 'generation'}
              onClick={async (_evenement, reactions) => {
                // La fenêtre ne se referme que sur un succès : un refus doit rester lisible, avec
                // l'aperçu que la génération vient de rafraîchir.
                if (await generation.generer()) {
                  reactions.closeModal(idFenetre);
                }
              }}
            >
              Générer le document
            </LoadingButton>
            <Button
              variant="secondary"
              disabled={occupe}
              onClick={(_evenement, reactions) => {
                reactions.closeModal(idFenetre);
              }}
            >
              Annuler
            </Button>
          </ModalFooter>
        </Modal>
      }
    >
      {libelleBouton}
    </Button>
  );
}
