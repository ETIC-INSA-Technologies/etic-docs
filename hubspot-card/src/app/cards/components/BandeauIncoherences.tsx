/**
 * Bandeau des incohérences entre l'étude et sa transaction HubSpot (cahier §5.1.1).
 *
 * Affiché tant qu'une incohérence est ouverte : identifiant en double, transaction renommée,
 * type de contrat contradictoire. Chacune montre côte à côte ce qui se compare (HubSpot /
 * ETIC Docs) puis le message : ce qui n'a qu'un côté (le nom de la transaction, une phase mal
 * répartie), et quoi corriger ; tout est rédigé par le serveur. Quand HubSpot
 * est déjà juste, le serveur propose aussi une **correction** — faire suivre l'étude (identifiant,
 * type de contrat) ou la rattacher à cette transaction — dont il rédige le libellé : la carte se
 * contente d'afficher le bouton. Sinon, l'incohérence disparaît au rechargement qui suit la
 * correction de la transaction.
 *
 * Titre (la nature), écart et message sont servis rédigés : la carte n'a aucune table de libellés.
 * Le bloc porte aussi l'échec de la dernière correction, affiché sous le bouton qui l'a
 * déclenchée — dans l'état vide comme sur une étude existante.
 *
 * Un phasage incohérent qui se répare dans l'onglet Contenu (`reparation_contenu`) — répartition
 * des JEH, livrables et éléments client rattachés à aucune phase (GEN-16) — porte son bouton,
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
import type {
  CorrectionCarte,
  Incoherence,
  ReparationContenu,
  VerificationMontants,
} from '../api/types.ts';
import { AlerteErreur } from './erreurs.tsx';

/** Ouvre la correction du contenu sur ce qu'elle répare. */
export type OuvrirReparation = (reparation: ReparationContenu) => void;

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
}

export function BandeauIncoherences({
  incoherences,
  verificationMontants,
  correction,
  correctionEnCours,
  erreurCorrection,
  onCorriger,
  onReparer,
}: ProprietesBandeauIncoherences) {
  if (incoherences.length === 0 && !erreurCorrection && !verificationMontants) {
    return null;
  }
  return (
    <Flex direction="column" gap="extra-small">
      {incoherences.map((incoherence) => {
        const reparation = incoherence.reparation_contenu;
        return (
          <Alert
            key={incoherence.id}
            title={incoherence.nature_libelle}
            variant={
              incoherence.actions_fermees.length > 0 ? 'error' : 'warning'
            }
          >
            <Flex direction="column" gap="extra-small">
              <TableauEcart lignes={incoherence.comparaison} />
              <Text>{incoherence.message}</Text>
              {onReparer && reparation ? (
                <Flex direction="row">
                  <Button
                    variant="primary"
                    size="sm"
                    testId="reparer-contenu"
                    onClick={() => {
                      onReparer(reparation);
                    }}
                  >
                    {reparation.libelle}
                  </Button>
                </Flex>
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
      {correction ? (
        <LoadingButton
          variant="primary"
          size="sm"
          loading={correctionEnCours}
          onClick={onCorriger}
        >
          {correction.libelle}
        </LoadingButton>
      ) : null}
      {erreurCorrection ? <AlerteErreur erreur={erreurCorrection} /> : null}
    </Flex>
  );
}
