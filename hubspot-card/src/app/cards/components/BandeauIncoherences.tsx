/**
 * Bandeau des incohérences entre l'étude et sa transaction HubSpot (cahier §5.1.1).
 *
 * Affiché tant qu'une incohérence est ouverte : identifiant en double, transaction renommée,
 * type de contrat contradictoire. Chacune montre côte à côte ce qui se compare (HubSpot /
 * ETIC Docs) puis le message : ce qui n'a qu'un côté (le nom de la transaction, une phase mal
 * répartie), et quoi corriger ; tout est rédigé par le serveur. Quand HubSpot
 * est déjà juste, le serveur propose aussi une **correction** — faire suivre l'étude (identifiant,
 * type de contrat) ou la rattacher à cette transaction, écrire les montants dans HubSpot — dont il
 * rédige le libellé, court, le détail de ce qu'elle écrira s'il y a lieu, et dit quelles
 * incohérences elle lève : la carte place le détail et le bouton dans l'alerte de la première,
 * sous toutes à défaut. Une incohérence portée par le JSON
 * (`resynchronisable`) ne se lève qu'à la synchronisation qui suit une correction dans HubSpot :
 * son alerte porte « Rafraîchir la synchro ».
 *
 * Titre (la nature), écart et message sont servis rédigés : la carte n'a aucune table de libellés.
 * Le bloc porte aussi l'échec de la dernière correction, affiché sous le bouton qui l'a
 * déclenchée — dans l'état vide comme sur une étude existante.
 *
 * Un phasage incohérent qui se répare dans l'onglet Contenu (`reparation_contenu`) — répartition
 * des JEH, livrables et éléments client rattachés à aucune phase (GEN-16) —, ou un montant
 * incohérent sur une étude à phases (elles peuvent être fausses et le montant juste) porte son bouton,
 * au libellé rédigé par le serveur, quand le parent sait ouvrir cette correction (`onReparer`) :
 * l'onglet Contenu, sur les seuls éléments en cause.
 *
 * Sous les incohérences, l'avertissement « vérification des montants impossible » (§15.37) : ce
 * que HubSpot ne renseigne pas pour qu'un contrôle des montants compare. Ce n'est pas une
 * incohérence — il ne ferme rien, et disparaît dès que les valeurs sont dans HubSpot.
 */

import {
  Alert,
  Button,
  Flex,
  LoadingButton,
  Text,
} from '@hubspot/ui-extensions';

import { TableauEcart } from './TableauEcart.tsx';

import type { ErreurApi } from '../api/client.ts';
import { ACTION_PHASAGE } from '../api/types.ts';
import type {
  CorrectionCarte,
  Destination,
  Incoherence,
  ReparationContenu,
  VerificationMontants,
} from '../api/types.ts';
import { enumerer, nomIntervenant } from '../format.ts';
import { AlerteErreur } from './erreurs.tsx';

/** Ouvre la correction du contenu sur ce qu'elle répare. */
export type OuvrirReparation = (reparation: ReparationContenu) => void;

/** Ouvre l'onglet où une incohérence se corrige (`destination`). */
export type OuvrirOnglet = (onglet: Destination['onglet']) => void;

interface ProprietesBandeauIncoherences {
  incoherences: Incoherence[];
  /** Vérification des montants impossible (§15.37) ; `null` si rien ne manque. */
  verificationMontants: VerificationMontants | null;
  /**
   * Correction proposée par le serveur. AUTH-06 : c'est une écriture, servie aux seuls comptes
   * `eticdocs.write`.
   */
  correction: CorrectionCarte | null;
  correctionEnCours: boolean;
  /** Échec de la dernière correction, avec la conduite à tenir. */
  erreurCorrection: ErreurApi | null;
  onCorriger: () => void;
  /** Ouvre la correction du contenu ; `null` : elle n'est pas offerte ici. */
  onReparer: OuvrirReparation | null;
  /** La correction du contenu est fermée par une autre incohérence : son bouton reste, grisé. */
  reparationBloquee: boolean;
  /** Ouvre l'onglet d'une `destination` ; `null` : pas d'onglets (transaction sans étude). */
  onAller: OuvrirOnglet | null;
  /** « Rafraîchir la synchro » ; `null` : pas offerte (compte `read`, transaction sans étude). */
  onResynchroniser: (() => void) | null;
  resynchronisationEnCours: boolean;
}

export function BandeauIncoherences({
  incoherences,
  verificationMontants,
  correction,
  correctionEnCours,
  erreurCorrection,
  onCorriger,
  onReparer,
  reparationBloquee,
  onAller,
  onResynchroniser,
  resynchronisationEnCours,
}: ProprietesBandeauIncoherences) {
  if (incoherences.length === 0 && !erreurCorrection && !verificationMontants) {
    return null;
  }
  // La correction du serveur va dans l'alerte de la première incohérence qu'elle lève ; aucune
  // affichée, sous toutes.
  const levees = new Set(correction?.incoherences_levees ?? []);
  const porteuse = incoherences.find((incoherence) =>
    levees.has(incoherence.id),
  )?.id;
  const boutonCorrection = correction ? (
    <LoadingButton
      variant="primary"
      size="sm"
      loading={correctionEnCours}
      onClick={onCorriger}
    >
      {correction.libelle}
    </LoadingButton>
  ) : null;
  // Ce que la correction écrira : en texte, le libellé d'un bouton ne passant pas à la ligne.
  const detailCorrection = correction?.detail ? (
    <Text variant="microcopy">{correction.detail}</Text>
  ) : null;
  // Ce qui grise la correction du contenu : les incohérences qui ferment le phasage, nommées
  // sous le titre de leur alerte, déjà servies dans l'ordre où les traiter.
  const bloquantes = incoherences
    .filter((incoherence) =>
      incoherence.actions_fermees.includes(ACTION_PHASAGE),
    )
    .map((incoherence) => `« ${incoherence.nature_libelle} »`);
  const motifBlocage =
    bloquantes.length > 0
      ? `Disponible après correction de ${enumerer(bloquantes)}.`
      : 'Disponible une fois corrigées les incohérences qui suspendent les modifications.';
  // Même écart entre les alertes que celui de la carte entre ses blocs (`medium`).
  return (
    <Flex direction="column" gap="medium">
      {incoherences.map((incoherence) => {
        const reparation =
          onReparer || reparationBloquee
            ? incoherence.reparation_contenu
            : null;
        const corrigee = incoherence.id === porteuse ? boutonCorrection : null;
        const resynchroniser =
          onResynchroniser && incoherence.resynchronisable
            ? onResynchroniser
            : null;
        const destination = onAller ? incoherence.destination : null;
        return (
          <Alert
            key={incoherence.id}
            title={incoherence.nature_libelle}
            variant={
              incoherence.actions_fermees.length > 0 ? 'error' : 'warning'
            }
          >
            <Flex direction="column" gap="small">
              <TableauEcart lignes={incoherence.comparaison} />
              <Text>{incoherence.message}</Text>
              {incoherence.contacts_a_associer.length > 0 ? (
                <Text format={{ fontWeight: 'demibold' }}>
                  {`À associer : ${incoherence.contacts_a_associer
                    .map(({ nom, hubspot_contact_id }) =>
                      nomIntervenant(nom, hubspot_contact_id),
                    )
                    .join(', ')}`}
                </Text>
              ) : null}
              {corrigee ? detailCorrection : null}
              {correction &&
              porteuse !== undefined &&
              incoherence.id !== porteuse &&
              levees.has(incoherence.id) ? (
                <Text variant="microcopy">
                  {`Levée aussi par « ${correction.libelle} », plus haut.`}
                </Text>
              ) : null}
              {reparation || corrigee || resynchroniser || destination ? (
                <Flex direction="row" gap="small" wrap="wrap">
                  {reparation ? (
                    <Button
                      variant="primary"
                      size="sm"
                      testId="reparer-contenu"
                      disabled={onReparer === null}
                      onClick={() => {
                        onReparer?.(reparation);
                      }}
                    >
                      {reparation.libelle}
                    </Button>
                  ) : null}
                  {corrigee}
                  {destination ? (
                    <Button
                      variant="primary"
                      size="sm"
                      testId="aller-correction"
                      onClick={() => {
                        onAller?.(destination.onglet);
                      }}
                    >
                      {destination.libelle}
                    </Button>
                  ) : null}
                  {resynchroniser ? (
                    <LoadingButton
                      variant="secondary"
                      size="sm"
                      testId="resynchroniser-incoherence"
                      loading={resynchronisationEnCours}
                      onClick={resynchroniser}
                    >
                      Rafraîchir la synchro
                    </LoadingButton>
                  ) : null}
                </Flex>
              ) : null}
              {reparation && onReparer === null ? (
                <Text variant="microcopy">{motifBlocage}</Text>
              ) : null}
            </Flex>
          </Alert>
        );
      })}
      {verificationMontants ? (
        <Alert title="Montants non vérifiés" variant="warning">
          {verificationMontants.message}
        </Alert>
      ) : null}
      {porteuse === undefined && boutonCorrection ? (
        <Flex direction="column" gap="small">
          {detailCorrection}
          {boutonCorrection}
        </Flex>
      ) : null}
      {erreurCorrection ? <AlerteErreur erreur={erreurCorrection} /> : null}
    </Flex>
  );
}
