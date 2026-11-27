/**
 * En-tête de la carte d'étude : numéro, fraîcheur et « Rafraîchir la synchro » (HUB-04), « Ouvrir
 * l'admin » pour un compte `manage` (HUB-05), puis le motif des actions masquées (§7.1).
 *
 * Une action interdite n'est pas désactivée mais **masquée** ; l'en-tête dit pourquoi, une fois
 * pour toute la carte : compte en lecture seule, ou écritures suspendues par une incohérence —
 * sauf la synchro, le phasage et la fenêtre de génération, qu'un contenu incohérent laisse
 * ouverts, sans génération possible (§7.1, MET-10).
 *
 * « Rafraîchir la synchro » ne demande que le droit d'écrire, comme côté serveur : c'est elle qui
 * lève une incohérence corrigée dans HubSpot. Comme toute écriture, elle attend le contexte
 * vérifié : celui lu en base seule s'affiche avant la vérification de cohérence.
 */

import { Flex, Heading, LoadingButton, Text } from '@hubspot/ui-extensions';

import type { EtudeCarte, Fraicheur } from '../api/types.ts';
import { MOTIF_VERIFICATION, type DrapeauxEcriture } from '../drapeaux.ts';
import { formaterHorodatage } from '../format.ts';
import { LienAdmin } from './Communs.tsx';

/** Pourquoi des actions manquent ; `null` quand toutes sont offertes. */
function motifActionsMasquees(drapeaux: DrapeauxEcriture): string | null {
  if (!drapeaux.peutEcrire) {
    return 'Consultation seule : votre compte ne permet pas de modifier cette étude.';
  }
  if (drapeaux.verificationEnCours) {
    return MOTIF_VERIFICATION;
  }
  if (drapeaux.ecritureOuverte) {
    return null;
  }
  // La synchro reste offerte à qui peut écrire. La fenêtre de génération s'ouvre, mais son
  // aperçu dit la génération refusée : toute incohérence qui suspend les écritures refuse aussi
  // la génération (MET-10).
  const ouvertes = [
    'la synchro',
    drapeaux.phasageOuvert ? 'l’analyse' : null,
    drapeaux.generationOuverte ? 'la fenêtre de génération' : null,
  ].filter((action): action is string => action !== null);
  const derniere = ouvertes.pop();
  const liste =
    ouvertes.length > 0 ? `${ouvertes.join(', ')} et ${derniere}` : derniere;
  const sauf = `Modifications suspendues tant que l’incohérence n’est pas levée, sauf ${liste}`;
  return drapeaux.generationOuverte
    ? `${sauf}, où la génération reste refusée.`
    : `${sauf}.`;
}

interface ProprietesEnTeteEtude {
  etude: EtudeCarte;
  /** `null` : l'étude n'a jamais été synchronisée. */
  fraicheur: Fraicheur | null;
  drapeaux: DrapeauxEcriture;
  resynchronisationEnCours: boolean;
  onResynchroniser: () => void;
}

export function EnTeteEtude({
  etude,
  fraicheur,
  drapeaux,
  resynchronisationEnCours,
  onResynchroniser,
}: ProprietesEnTeteEtude) {
  const motif = motifActionsMasquees(drapeaux);
  return (
    <Flex direction="column" gap="extra-small">
      <Flex
        direction="row"
        justify="between"
        align="center"
        gap="small"
        wrap="wrap"
      >
        <Flex direction="row" align="baseline" gap="small" wrap="wrap">
          <Heading testId="titre-etude">{`Étude ${etude.numero}`}</Heading>
          <Text variant="microcopy">
            {fraicheur
              ? `Synchronisée le ${formaterHorodatage(fraicheur.sync_at)}`
              : 'Jamais synchronisée'}
          </Text>
        </Flex>
        <Flex direction="row" align="center" gap="medium" wrap="wrap">
          {drapeaux.synchroOuverte ? (
            <LoadingButton
              variant="secondary"
              size="sm"
              testId="rafraichir-synchro"
              loading={resynchronisationEnCours}
              onClick={onResynchroniser}
            >
              Rafraîchir la synchro
            </LoadingButton>
          ) : null}
          <LienAdmin />
        </Flex>
      </Flex>
      {motif ? (
        <Text variant="microcopy" testId="motif-actions">
          {motif}
        </Text>
      ) : null}
    </Flex>
  );
}
