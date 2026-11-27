/**
 * Fenêtre de génération d'un document (HUB-08, HUB-09, §15.14) : choix du type, aperçu, demandes
 * du serveur (`Demandes.tsx` : désignation, confirmation), données manquantes, puis « Générer ».
 * Le taux de rétribution ne se règle pas ici : un taux manquant est une donnée manquante, qui
 * renvoie à l'onglet « Intervenants » (GEN-08).
 *
 * La carte d'étude n'a qu'**une** génération pour tous ses déclencheurs (bouton « Nouveau … »,
 * entrée « Faire un … » d'un document signé, ligne d'intervenant ou de livrable). Son seul
 * appelant, `milieu/generation/FenetreUnique.tsx`, tient l'état (`useGeneration`) : il fixe la
 * cible à l'ouverture (`onOuverture`), ne remplit que la copie ouverte (`fermee`) et fournit
 * l'action sous une donnée manquante (`actionDonneeManquante`).
 */

import {
  Alert,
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

import type { ReactNode } from 'react';

import type { DonneeManquante, TypeGenerable } from '../../api/types.ts';
import type { EmplacementOnglet } from '../../extension.ts';
import type { EtatGeneration } from '../../hooks/useGeneration.ts';
import {
  MOTIF_SAISIE_EN_COURS,
  SaisiesContext,
  useSaisies,
} from '../../hooks/useSaisies.ts';
import { AlerteErreur } from '../erreurs.tsx';
import { Demandes, DocumentExistant } from './Demandes.tsx';
import { DonneesManquantes } from './DonneesManquantes.tsx';
import { IncoherencesOuvertes } from './IncoherencesOuvertes.tsx';

interface ProprietesFenetreGeneration {
  generation: EtatGeneration;
  /** Identifiant unique de la fenêtre : une par déclencheur de la carte. */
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
  /** Noms des intervenants, pour une demande d'intervenant (MET-16) ; à défaut, leur identifiant. */
  nomsIntervenants: ReadonlyMap<string, string>;
  /** Relit le contexte de la carte : appelée à la fermeture après un refus pour incohérence. */
  onRafraichirContexte: () => void;
  /**
   * L'appelant fixe la cible, puis remet la génération à zéro et simule le type imposé une fois
   * ses options à jour : la fenêtre repart vierge à chaque ouverture, un aperçu vieux de dix
   * minutes ne disant plus ce que la génération ferait maintenant.
   */
  onOuverture: () => void;
  /** Appelée à la fermeture, après la relecture éventuelle et la remise à zéro. */
  onFermeture: () => void;
  /**
   * Copie d'une fenêtre qui n'est pas celle ouverte : le `Modal` seul, sans corps. Le contenu d'un
   * `overlay` est transmis à l'hôte même fermé ; une copie par déclencheur n'en porte donc rien.
   */
  fermee: boolean;
  /** Action proposée sous une donnée manquante (régler le taux), ou rien. */
  actionDonneeManquante: (manquante: DonneeManquante) => ReactNode;
}

export function FenetreGeneration({
  generation,
  idFenetre,
  titreFenetre,
  typesProposables,
  typeImpose,
  nomsIntervenants,
  onRafraichirContexte,
  onOuverture,
  onFermeture,
  fermee,
  actionDonneeManquante,
}: ProprietesFenetreGeneration) {
  // Seul `closeOverlay` referme la fenêtre : le second argument des `onClick`
  // (`reactions.closeModal`) est sans effet sur la plateforme 2026.03.
  const { closeOverlay } = useExtensionActions<EmplacementOnglet>();
  const { apercu, actionEnCours } = generation;
  const occupe = actionEnCours !== null;
  // Une correction ouverte ou un acompte modifié retient « Générer » : la génération partirait
  // sans eux, et la fenêtre, refermée au succès, emporterait la saisie.
  const saisies = useSaisies();
  // Le refus d'une génération fait foi sur l'aperçu : il est plus récent que lui.
  const manquantes =
    generation.manquantesDuRefus.length > 0
      ? generation.manquantesDuRefus
      : (apercu?.donnees_manquantes ?? []);
  const incoherences = apercu?.incoherences_ouvertes ?? [];
  const sourcesIndisponibles = apercu?.sources_indisponibles ?? [];
  const regeneration = apercu?.regeneration ?? null;
  // Après « Générer plutôt un … », le type choisi n'est pas dans la liste : elle reste vide,
  // et y reprendre un type revient au document d'origine.
  const typeDansLaListe = typesProposables.some(
    (type) => type.id === generation.typeChoisiId,
  );

  const proprietesFenetre = {
    id: idFenetre,
    title: titreFenetre,
    // `lg` : le choix du type entraîne la simulation, les manques et la confirmation dans la
    // même fenêtre. En `md`, tout cela défilait.
    width: 'lg' as const,
    onOpen: onOuverture,
    onClose: () => {
      // Relu à la fermeture, pas au refus : le bandeau d'incohérence retire ce bouton, et
      // avec lui la fenêtre encore ouverte qui affiche le refus. Une correction enregistrée
      // aussi : elle a pu ouvrir ou lever un phasage incohérent, que le bandeau doit suivre.
      if (
        generation.refusIncoherence ||
        generation.incoherencesCreees !== null
      ) {
        onRafraichirContexte();
      }
      generation.reinitialiser();
      onFermeture();
    },
  };

  if (fermee) {
    return (
      <Modal {...proprietesFenetre}>
        <ModalBody>
          <LoadingSpinner label="Ouverture…" size="extra-small" />
        </ModalBody>
      </Modal>
    );
  }

  return (
    <Modal {...proprietesFenetre}>
      <ModalBody>
        {/* Les blocs de la fenêtre (type, demandes, incohérences, manques) espacés entre eux plus
            que leurs propres lignes. */}
        <Flex direction="column" gap="medium">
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
                label: `${type.libelle} (${type.code_affiche})`,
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
            <Flex direction="column" gap="medium">
              {/* Le type n'est redit que si la liste déroulante ne le montre pas : avenant
                  imposé, ou avenant choisi par « Générer plutôt un … », absent de la liste. Le nom
                  du fichier, lui, n'est dit nulle part ailleurs. */}
              <Flex direction="column" gap="flush">
                {typeImpose === undefined && typeDansLaListe ? null : (
                  <Text format={{ fontWeight: 'demibold' }}>
                    {apercu.type_libelle} ({apercu.type_code_affiche})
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

              {/* Ce que le serveur demande, dans son ordre : désignation, puis confirmation. */}
              <SaisiesContext.Provider value={saisies.signaler}>
                <Demandes
                  generation={generation}
                  nomsIntervenants={nomsIntervenants}
                  occupe={occupe}
                />
              </SaisiesContext.Provider>

              <IncoherencesOuvertes incoherences={incoherences} />

              <DonneesManquantes
                manquantes={manquantes}
                action={actionDonneeManquante}
                forcable={generation.forcable}
              />

              {manquantes.length > 0 || incoherences.length > 0 ? (
                // En ligne : seul dans la colonne, le bouton en prendrait toute la largeur.
                <Flex direction="row">
                  <LoadingButton
                    variant="secondary"
                    size="sm"
                    disabled={occupe}
                    loading={actionEnCours === 'simulation'}
                    onClick={generation.resimuler}
                  >
                    Revérifier après correction
                  </LoadingButton>
                </Flex>
              ) : null}

              {/* GEN-06 — un brouillon généré cède sa place sans rien demander, mais c'est un
                  fichier qui bouge : il faut le dire. Un document envoyé ou signé, lui, fait
                  l'objet d'une demande de confirmation, rendue ci-dessus. */}
              {regeneration?.issue === 'remplacement' ? (
                <Alert title="Un brouillon sera remplacé" variant="info">
                  <Flex direction="column" gap="extra-small">
                    <Text>{regeneration.message}</Text>
                    <DocumentExistant regeneration={regeneration} />
                  </Flex>
                </Alert>
              ) : null}
            </Flex>
          ) : null}

          {/* Refus de la dernière action, sans rien effacer de la fenêtre (NFR-06). */}
          {/* Un refus pour données manquantes se lit dans leur liste, ci-dessus. */}
          {generation.erreur && generation.manquantesDuRefus.length === 0 ? (
            <AlerteErreur erreur={generation.erreur} />
          ) : null}

          {/* Aperçu refusé : sans aperçu, ni « Revérifier » ni la liste (un type imposé n'en a
              pas, et y reprendre le même type ne relance rien) ne permettent de réessayer. */}
          {generation.erreur &&
          apercu === null &&
          generation.typeChoisiId !== null ? (
            <Flex direction="row">
              <LoadingButton
                variant="secondary"
                size="sm"
                disabled={occupe}
                loading={actionEnCours === 'simulation'}
                onClick={generation.resimuler}
              >
                Réessayer
              </LoadingButton>
            </Flex>
          ) : null}

          {saisies.enCours ? (
            <Text variant="microcopy">{MOTIF_SAISIE_EN_COURS}</Text>
          ) : null}
        </Flex>
      </ModalBody>
      <ModalFooter>
        <LoadingButton
          variant="primary"
          disabled={!generation.generable || saisies.enCours}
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
        {/* GEN-21 — proposé par le serveur à un compte `manage` seul : les données manquantes
            restent en balise dans le document, et la carte les récapitule. */}
        {generation.forcable ? (
          <LoadingButton
            variant="secondary"
            disabled={!generation.forcageDisponible || saisies.enCours}
            loading={actionEnCours === 'generation'}
            onClick={async () => {
              if (await generation.generer(true)) {
                closeOverlay(idFenetre);
              }
            }}
          >
            Générer quand même
          </LoadingButton>
        ) : null}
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
