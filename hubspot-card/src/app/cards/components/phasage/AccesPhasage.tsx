/**
 * Phasage technique dans la barre latérale (HUB-07, §5.6) : le résumé, et l'accès au détail.
 *
 * La carte vit dans une colonne de quelques centaines de pixels. Le parcours du phasage —
 * fichier analysé, manques, écarts avec HubSpot côte à côte, aperçu des phases avant
 * confirmation — n'y tenait pas : il y était empilé sous la liste des documents, repoussant tout
 * le reste hors de l'écran. Il vit désormais dans un **panneau** (`Panel` du SDK), ouvert depuis
 * ici et large de toute la hauteur de la fiche.
 *
 * Ce qui reste dans la barre latérale est ce qui se lit d'un coup d'œil ou s'enchaîne sans
 * détour : l'état de l'analyse, le PDF déposé, le premier chargement, l'absence d'analyse. Le
 * PDF n'étant pas un document d'étude (§15.11), ce lien est le seul accès au fichier depuis la
 * carte. Le dépôt lui-même
 * reste dans l'emplacement d'actions de la section (§7.1) : c'est l'entrée du parcours. Le
 * bouton d'ouverture, lui, est ici et non dans cet emplacement, parce qu'il n'a de sens
 * qu'accolé à l'état qu'il détaille.
 *
 * **Ce qui s'affiche des deux côtés, jamais en même temps.** Deux blocs appartiennent au
 * parcours, pas à une surface : le refus d'une action et l'échec d'une lecture. Chacun peut
 * naître d'un bouton de la barre latérale ou d'un bouton du panneau. Ils sont donc rendus dans
 * les deux, et la barre latérale masque les siens tant que le panneau est ouvert : lui seul est
 * alors lu. La page de dépôt (AUTH-09) s'ouvre, elle, dans une fenêtre HubSpot, panneau refermé
 * (`EticDocsCard.tsx`).
 *
 * **Une convention cadre n'a pas de phases** (§5.6) : rien ne s'affiche, pas même le titre.
 */

import {
  Button,
  Divider,
  Flex,
  LoadingSpinner,
  Panel,
  PanelBody,
  PanelSection,
  StatusTag,
  Text,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import { varianteEtatAnalyse } from '../../phasage.ts';
import { AlerteErreur } from '../erreurs.tsx';
import { FichierPhasage } from './FichierPhasage.tsx';
import { SuiviPhasage, type ProprietesSuiviPhasage } from './SuiviPhasage.tsx';

/**
 * Un seul panneau de phasage par carte : l'étude n'a qu'une analyse ouverte à la fois. Exporté
 * pour que la carte le referme avant d'ouvrir la page de dépôt.
 */
export const ID_PANNEAU_PHASAGE = 'etic-docs-phasage';

/** Le même quatuor que le panneau, qu'il reçoit tel quel. */
type ProprietesAccesPhasage = ProprietesSuiviPhasage;

export function AccesPhasage({
  phasage,
  ecritureOuverte,
  portalId,
  nomsIntervenants,
}: ProprietesAccesPhasage) {
  /*
   * Le panneau est ouvert : la barre latérale se tait sur ce que le panneau dit déjà.
   *
   * `ouvertures` sert de clé au contenu : le SDK ne démonte pas le sous-arbre d'un `overlay`
   * en le fermant, et une confirmation armée — « reprendre de zéro », destructif — se
   * retrouverait telle quelle à la réouverture. Chaque ouverture repart donc d'un état neuf,
   * comme la fenêtre de création le fait avec son `onOpen`.
   */
  const [ouvert, setOuvert] = useState(false);
  const [ouvertures, setOuvertures] = useState(0);

  if (!phasage.affichable) {
    return null;
  }

  const { analyse } = phasage;

  return (
    <Flex direction="column" gap="small">
      <Divider />

      <Flex
        direction="row"
        justify="between"
        align="center"
        gap="small"
        wrap="wrap"
      >
        <Flex direction="row" align="center" gap="small" wrap="wrap">
          <Text format={{ fontWeight: 'demibold' }}>Phasage technique</Text>
          {analyse ? (
            // Libellé rédigé par le serveur ; la carte n'en choisit que la couleur.
            <StatusTag variant={varianteEtatAnalyse(analyse.etat)} hollow>
              {analyse.etat_libelle}
            </StatusTag>
          ) : null}
        </Flex>

        {/* Sans analyse, le panneau n'aurait rien à montrer que la phrase affichée juste en
            dessous : pas de bouton, et pas de sous-arbre construit pour rien — le contenu
            d'un `overlay` est rendu et transmis à l'hôte même panneau fermé. */}
        {analyse ? (
          <Button
            variant="secondary"
            size="sm"
            overlay={
              <Panel
                id={ID_PANNEAU_PHASAGE}
                title="Phasage technique"
                width="lg"
                // `modal` : le panneau prend le focus et le rend à la carte en se fermant. Le
                // suivi de l'analyse, lui, tourne dans `usePhasage` au niveau de la carte — il
                // continue d'interroger le serveur panneau fermé (PHA-03).
                variant="modal"
                onOpen={() => {
                  setOuvertures((faites) => faites + 1);
                  setOuvert(true);
                }}
                onClose={() => {
                  setOuvert(false);
                }}
              >
                <PanelBody>
                  <PanelSection>
                    <SuiviPhasage
                      key={ouvertures}
                      phasage={phasage}
                      ecritureOuverte={ecritureOuverte}
                      portalId={portalId}
                      nomsIntervenants={nomsIntervenants}
                    />
                  </PanelSection>
                </PanelBody>
              </Panel>
            }
          >
            Ouvrir
          </Button>
        ) : null}
      </Flex>

      {/* Le PDF n'est pas dans la liste des documents : il s'ouvre d'ici. */}
      {analyse ? <FichierPhasage analyse={analyse} /> : null}

      {phasage.chargement ? (
        <LoadingSpinner
          label="Lecture de l’état du phasage…"
          size="extra-small"
          showLabel
        />
      ) : null}

      {/* « Aucune analyse » ne se dit que sur une lecture aboutie : après un échec, l'alerte
          ci-dessous est le seul message juste — la carte ne sait alors rien de l'étude. */}
      {analyse === null && !phasage.chargement && !phasage.erreur ? (
        <Text variant="microcopy">
          Aucun phasage technique n’a encore été analysé pour cette étude.
        </Text>
      ) : null}

      {/* Les blocs du parcours, que le panneau porte aussi : il les montre dès qu'il est
          ouvert, la barre latérale prend le relais à la fermeture. */}
      {ouvert ? null : (
        <>
          {/* L'échec d'une lecture n'efface pas ce qui est déjà affiché (NFR-06). */}
          {phasage.erreur ? <AlerteErreur erreur={phasage.erreur} /> : null}

          {/* Refus de la dernière action, dont la demande de lien de dépôt. */}
          {phasage.erreurAction ? (
            <AlerteErreur erreur={phasage.erreurAction} />
          ) : null}

          {/* Le suivi s'est arrêté de lui-même : sans ce rappel, la barre latérale afficherait
              « en cours » indéfiniment (PHA-03). */}
          {phasage.suiviInterrompu ? (
            <Flex direction="column" align="start" gap="extra-small">
              <Text variant="microcopy">
                L’analyse dure plus longtemps que prévu.
              </Text>
              <Button variant="secondary" size="sm" onClick={phasage.recharger}>
                Actualiser
              </Button>
            </Flex>
          ) : null}
        </>
      )}
    </Flex>
  );
}
