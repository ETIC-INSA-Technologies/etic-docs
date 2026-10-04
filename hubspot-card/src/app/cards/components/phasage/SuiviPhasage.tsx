/**
 * Suivi de l'analyse du phasage technique dans la section « Documents d'étude » (HUB-07, §5.6).
 *
 * Un seul bloc porte tout le parcours, parce qu'il n'a qu'un fil : déposer, suivre, comprendre
 * ce qui bloque, choisir une issue, vérifier l'aperçu, confirmer. Ce qui change d'un état à
 * l'autre, c'est ce qu'il y a à lire et à faire, pas l'endroit où le lire.
 *
 * **Ce que voit un `eticdocs.read`** : l'état et son libellé, le fichier analysé, les manques,
 * les écarts, l'aperçu d'une analyse prête — et **aucun bouton**. Les actions sont des
 * écritures (AUTH-06) ; une incohérence ouverte les retire aussi, la consultation restant
 * entière (§5.1.1).
 *
 * **Une convention cadre n'a pas de phases** (§5.6) : le bloc ne s'affiche pas du tout.
 */

import {
  Alert,
  Button,
  Divider,
  Flex,
  LoadingButton,
  LoadingSpinner,
  StatusTag,
  Text,
} from '@hubspot/ui-extensions';

import {
  ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE,
  ETAT_ANALYSE_ABANDONNEE,
  ETAT_ANALYSE_ECHOUEE,
  ETAT_ANALYSE_EN_ATTENTE,
  ETAT_ANALYSE_EN_COURS,
  ETAT_ANALYSE_INCOMPLETE,
  ETAT_ANALYSE_PRETE,
} from '../../api/types.ts';
import type { EtatPhasageCarte } from '../../hooks/usePhasage.ts';
import { formaterHorodatage } from '../../format.ts';
import { varianteEtatAnalyse } from '../../phasage.ts';
import { AlerteErreur } from '../erreurs.tsx';
import { ApercuPhasage } from './ApercuPhasage.tsx';
import { BoutonReprise } from './BoutonReprise.tsx';
import { EcartsPhasage } from './EcartsPhasage.tsx';
import { IssuesAttente } from './IssuesAttente.tsx';
import { LienDepotPhasage } from './LienDepotPhasage.tsx';
import { ManquesPhasage } from './ManquesPhasage.tsx';

interface ProprietesSuiviPhasage {
  phasage: EtatPhasageCarte;
  /**
   * AUTH-06 et §5.1.1 : le compte détient `eticdocs.write` **et** aucune incohérence n'est
   * ouverte. Faux ⇒ aucune action, la consultation reste complète.
   */
  ecritureOuverte: boolean;
  /** Identifiant du portail, pour les liens vers les fiches contact de l'aperçu (HUB-03). */
  portalId: number;
  /** Noms des intervenants lus dans HubSpot, pour le rapprochement de l'aperçu (HUB-03). */
  nomsIntervenants: ReadonlyMap<string, string>;
}

export function SuiviPhasage({
  phasage,
  ecritureOuverte,
  portalId,
  nomsIntervenants,
}: ProprietesSuiviPhasage) {
  // Une convention cadre n'a pas de phases : ni état, ni dépôt, ni message d'absence.
  if (!phasage.affichable) {
    return null;
  }

  const { analyse } = phasage;
  const erreurAnalyse = analyse?.erreur ?? null;
  // L'indisponibilité de HubSpot pendant le contrôle est racontée par le bloc des écarts, qui
  // est le seul endroit où elle a un sens : « vide » n'y veut pas dire « rien à signaler ».
  const erreurDejaDite =
    analyse?.etat === ETAT_ANALYSE_EN_ATTENTE &&
    erreurAnalyse?.code === ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE;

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
        <Text format={{ fontWeight: 'demibold' }}>Phasage technique</Text>
        {analyse ? (
          // Libellé rédigé par le serveur ; la carte n'en choisit que la couleur.
          <StatusTag variant={varianteEtatAnalyse(analyse.etat)} hollow>
            {analyse.etat_libelle}
          </StatusTag>
        ) : null}
      </Flex>

      {phasage.chargement ? (
        <LoadingSpinner
          label="Lecture de l’état du phasage…"
          size="extra-small"
          showLabel
        />
      ) : null}

      {/* L'échec d'une lecture n'efface pas ce qui est déjà affiché (NFR-06). */}
      {phasage.erreur ? <AlerteErreur erreur={phasage.erreur} /> : null}

      {/* « Aucune analyse » ne se dit que sur une lecture aboutie : après un échec, l'alerte
          ci-dessus est le seul message juste — la carte ne sait alors rien de l'étude. */}
      {analyse === null && !phasage.chargement && !phasage.erreur ? (
        <Text variant="microcopy">
          Aucun phasage technique n’a encore été analysé pour cette étude.
        </Text>
      ) : null}

      {analyse ? (
        <Flex direction="column" gap="small">
          <Flex direction="column" gap="flush">
            <Text>{analyse.fichier}</Text>
            <Text variant="microcopy">
              Déposé le {formaterHorodatage(analyse.created_at)}
              {analyse.applique_le
                ? ` · appliqué le ${formaterHorodatage(analyse.applique_le)}`
                : ` · mis à jour le ${formaterHorodatage(analyse.updated_at)}`}
            </Text>
          </Flex>

          {erreurAnalyse && !erreurDejaDite ? (
            <Alert
              title={
                analyse.etat === ETAT_ANALYSE_ECHOUEE
                  ? 'Analyse interrompue'
                  : 'Analyse bloquée'
              }
              variant={
                analyse.etat === ETAT_ANALYSE_ECHOUEE ? 'error' : 'warning'
              }
            >
              {/* Message rédigé par le serveur pour l'utilisateur (NFR-06). */}
              {erreurAnalyse.message}
            </Alert>
          ) : null}

          {analyse.etat === ETAT_ANALYSE_EN_COURS ? (
            <Flex direction="column" gap="extra-small">
              <LoadingSpinner
                label="Analyse du phasage en cours…"
                size="extra-small"
                showLabel
              />
              <Text variant="microcopy">
                {phasage.suiviInterrompu
                  ? 'L’analyse dure plus longtemps que prévu.'
                  : 'Vous pouvez quitter cette fiche et revenir plus tard.'}
              </Text>
              {phasage.suiviInterrompu ? (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={phasage.recharger}
                >
                  Actualiser
                </Button>
              ) : null}
            </Flex>
          ) : null}

          {analyse.etat === ETAT_ANALYSE_INCOMPLETE ? (
            <ManquesPhasage manques={analyse.manques} />
          ) : null}

          {analyse.etat === ETAT_ANALYSE_EN_ATTENTE ? (
            <EcartsPhasage ecarts={analyse.ecarts} erreur={erreurAnalyse} />
          ) : null}

          {analyse.etat === ETAT_ANALYSE_PRETE ? (
            analyse.apercu ? (
              <ApercuPhasage
                apercu={analyse.apercu}
                portalId={portalId}
                nomsIntervenants={nomsIntervenants}
              />
            ) : (
              // L'aperçu est projeté à la demande : s'il manque, c'est que l'étude ou son JSON
              // a changé sous l'analyse. Mieux vaut le dire que laisser confirmer à l'aveugle.
              <Text variant="microcopy">
                L’aperçu n’a pas pu être préparé. Actualisez avant de confirmer.
              </Text>
            )
          ) : null}

          {analyse.etat === ETAT_ANALYSE_ABANDONNEE ? (
            <Text variant="microcopy">
              Déposez un nouveau phasage pour recommencer.
            </Text>
          ) : null}

          {ecritureOuverte &&
          (analyse.etat === ETAT_ANALYSE_INCOMPLETE ||
            analyse.etat === ETAT_ANALYSE_EN_ATTENTE) ? (
            <IssuesAttente
              contextes={analyse.contextes}
              actionEnCours={phasage.actionEnCours}
              onReverifier={phasage.reverifier}
              onCompleter={phasage.completer}
              onReprendre={phasage.reprendreDeZero}
            />
          ) : null}

          {ecritureOuverte && analyse.etat === ETAT_ANALYSE_PRETE ? (
            <Flex direction="column" gap="extra-small">
              <Divider size="extra-small" />
              <Text variant="microcopy">
                Confirmer remplace la synthèse, les phases, les livrables, les
                éléments à fournir par le client et les totaux du JSON d’étude.
              </Text>
              <LoadingButton
                variant="primary"
                size="sm"
                disabled={phasage.actionEnCours !== null || !analyse.apercu}
                loading={phasage.actionEnCours === 'application'}
                onClick={phasage.appliquer}
              >
                Appliquer au JSON d’étude
              </LoadingButton>
              <BoutonReprise
                actionEnCours={phasage.actionEnCours}
                onReprendre={phasage.reprendreDeZero}
              />
            </Flex>
          ) : null}
        </Flex>
      ) : null}

      {/* AUTH-09 : le lien vient d'être émis, il n'est affiché qu'une fois. */}
      {phasage.lienDepot ? (
        <LienDepotPhasage
          lien={phasage.lienDepot}
          onRetour={phasage.confirmerDepot}
        />
      ) : null}

      {/* Échec de la dernière action, sous les boutons qui l'ont déclenchée (NFR-06). */}
      {phasage.erreurAction ? (
        <AlerteErreur erreur={phasage.erreurAction} />
      ) : null}
    </Flex>
  );
}
