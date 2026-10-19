/**
 * Fenêtre de génération d'un document (HUB-08, HUB-09, §15.14) : choix du type, aperçu, données
 * manquantes, confirmation, puis « Générer ». Le parcours est décrit dans `ActionGeneration.tsx`.
 * Le taux de rétribution ne se règle pas ici : un taux manquant est une donnée manquante, qui
 * renvoie à la fenêtre « Rétribution » de « Gestion intervenants » (GEN-08).
 *
 * Un seul composant pour tous les déclencheurs : le bouton « Créer un document » d'une section ou
 * d'un intervenant (`ActionGeneration`), et l'entrée « Faire un avenant » d'un document signé
 * (`ActionAvenant`). L'état vient de l'appelant (`useGeneration`), qui fixe l'intervenant et le
 * document d'origine.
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
  useExtensionActions,
} from '@hubspot/ui-extensions';

import type { TypeGenerable } from '../../api/types.ts';
import type { EmplacementCarte } from '../../extension.ts';
import type { EtatGeneration } from '../../hooks/useGeneration.ts';
import { AlerteErreur } from '../erreurs.tsx';
import { ConfirmationRegeneration } from './ConfirmationRegeneration.tsx';
import { DonneesManquantes } from './DonneesManquantes.tsx';

interface ProprietesFenetreGeneration {
  generation: EtatGeneration;
  /** Identifiant unique de la fenêtre : une par section, par intervenant, par avenant. */
  idFenetre: string;
  titreFenetre: string;
  /**
   * Types proposés dans la liste déroulante. Vide quand `typeImpose` est fourni : la fenêtre
   * n'affiche alors pas de liste.
   */
  typesProposables: TypeGenerable[];
  /**
   * Type déjà choisi par le déclencheur (un avenant, §15.14) : la fenêtre le simule dès son
   * ouverture, sans liste à parcourir.
   */
  typeImpose?: number;
  /** Relit le contexte de la carte : appelée à la fermeture après un refus pour incohérence. */
  onRafraichirContexte: () => void;
}

export function FenetreGeneration({
  generation,
  idFenetre,
  titreFenetre,
  typesProposables,
  typeImpose,
  onRafraichirContexte,
}: ProprietesFenetreGeneration) {
  // Seul `closeOverlay` referme la fenêtre : le second argument des `onClick`
  // (`reactions.closeModal`) est sans effet sur la plateforme 2026.03.
  const { closeOverlay } = useExtensionActions<EmplacementCarte>();
  const { apercu, actionEnCours } = generation;
  const occupe = actionEnCours !== null;
  const manquantes = apercu?.donnees_manquantes ?? [];
  const sourcesIndisponibles = apercu?.sources_indisponibles ?? [];
  const regeneration = apercu?.regeneration ?? null;
  // Après « Créer plutôt un avenant », le type choisi n'est pas dans la liste : elle reste vide,
  // et y reprendre un type revient au document d'origine.
  const typeDansLaListe = typesProposables.some(
    (type) => type.id === generation.typeChoisiId,
  );

  return (
    <Modal
      id={idFenetre}
      title={titreFenetre}
      // `lg` : le choix du type entraîne la simulation, les manques et la confirmation dans la
      // même fenêtre. En `md`, tout cela défilait.
      width="lg"
      // La fenêtre repart vierge à chaque ouverture : un aperçu vieux de dix minutes ne dit
      // plus ce que la génération ferait maintenant. Un type imposé est simulé aussitôt.
      onOpen={() => {
        generation.reinitialiser();
        if (typeImpose !== undefined) {
          generation.choisirType(typeImpose);
        }
      }}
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
          {typeImpose === undefined ? (
            <Select
              label="Type de document"
              name="type-document"
              placeholder="Choisir un type"
              value={
                typeDansLaListe
                  ? (generation.typeChoisiId ?? undefined)
                  : undefined
              }
              readOnly={occupe}
              options={typesProposables.map((type) => ({
                label: `${type.libelle} (${type.code})`,
                value: type.id,
              }))}
              onChange={(valeur) => {
                generation.choisirType(Number(valeur));
              }}
            />
          ) : null}

          {actionEnCours === 'simulation' ? (
            <LoadingSpinner
              label="Vérification des données du document…"
              size="extra-small"
              showLabel
            />
          ) : null}

          {apercu ? (
            <Flex direction="column" gap="small">
              {/* Le type n'est redit que si la liste déroulante ne le montre pas : avenant
                  imposé, ou avenant choisi par « Créer plutôt un … », absent de la liste. Le nom
                  du fichier, lui, n'est dit nulle part ailleurs. */}
              <Flex direction="column" gap="flush">
                {typeImpose === undefined && typeDansLaListe ? null : (
                  <Text format={{ fontWeight: 'demibold' }}>
                    {apercu.type_libelle} ({apercu.type_code})
                  </Text>
                )}
                <Text variant="microcopy">Fichier : {apercu.nom_fichier}</Text>
              </Flex>

              {/* Codes machine côté serveur : l'écran ne les affiche pas, le journal les a. */}
              {sourcesIndisponibles.length > 0 ? (
                <Text variant="microcopy">
                  Une source de données n’a pas répondu : ce qui en dépend peut
                  apparaître comme manquant ci-dessous. Réessayez dans quelques
                  instants.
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

              {regeneration ? (
                <ConfirmationRegeneration
                  regeneration={regeneration}
                  accepte={generation.outrepasserConfirmation}
                  onChoisirAvenant={(avenant) => {
                    // L'avenant suggéré complète le document existant : il en est l'origine.
                    generation.choisirType(
                      avenant.id,
                      regeneration.document.id,
                    );
                  }}
                  onAccepter={generation.accepterRegeneration}
                  occupe={occupe}
                />
              ) : null}
            </Flex>
          ) : null}

          {/* Refus de la dernière action, sans rien effacer de la fenêtre (NFR-06). */}
          {generation.erreur ? (
            <AlerteErreur erreur={generation.erreur} />
          ) : null}

          {/* Aperçu refusé : sans aperçu, ni « Revérifier » ni la liste (un type imposé n'en a
              pas, et y reprendre le même type ne relance rien) ne permettent de réessayer. */}
          {generation.erreur &&
          apercu === null &&
          generation.typeChoisiId !== null ? (
            <LoadingButton
              variant="secondary"
              size="sm"
              disabled={occupe}
              loading={actionEnCours === 'simulation'}
              onClick={generation.resimuler}
            >
              Réessayer
            </LoadingButton>
          ) : null}
        </Flex>
      </ModalBody>
      <ModalFooter>
        <LoadingButton
          variant="primary"
          disabled={!generation.generable}
          loading={actionEnCours === 'generation'}
          onClick={async () => {
            // La fenêtre ne se referme que sur un succès : un refus doit rester lisible, avec
            // l'aperçu que la génération vient de rafraîchir.
            if (await generation.generer()) {
              closeOverlay(idFenetre);
            }
          }}
        >
          Générer le document
        </LoadingButton>
        <Button
          variant="secondary"
          disabled={occupe}
          onClick={() => {
            closeOverlay(idFenetre);
          }}
        >
          Annuler
        </Button>
      </ModalFooter>
    </Modal>
  );
}
