/**
 * Fenêtre de rétribution des intervenants (GEN-08), ouverte par la génération d'une **proposition
 * commerciale** : un contrôle par intervenant, pré-rempli avec les taux déjà enregistrés.
 *
 * **CHA-02** — le SDK UI Extensions n'offre aucun curseur : chaque taux se règle par un
 * `StepperInput`, champ numérique **à pas de 1 %**, borné de 0 à 100 et sans décimale. C'est le
 * contrôle que le cahier prévoit à défaut de curseur.
 *
 * **Les seuils viennent du serveur** (`seuil_usuel_min_pourcent`, `seuil_usuel_max_pourcent`) et
 * l'avertissement aussi (`message_inhabituel`) : aucun n'est écrit ici. Un taux hors seuils
 * **avertit sans bloquer** — il est inhabituel, pas invalide. Si le serveur ne sert pas ses
 * seuils, la carte n'avertit pas plutôt que d'en inventer.
 *
 * Les taux sont **enregistrés** avant la génération : ils vivent dans le JSON d'étude, et un
 * récapitulatif de mission ne peut pas être généré tant qu'ils n'y sont pas (GEN-04). Tant qu'une
 * saisie n'est pas enregistrée, « Générer » attend.
 *
 * **Chaque taux est nommé** (HUB-03) : le nom lu dans HubSpot par le serveur avec le contexte de
 * la carte, jamais stocké (MET-18), et le lien vers la fiche ; l'identifiant de contact à défaut.
 */

import {
  Alert,
  Flex,
  Link,
  LoadingButton,
  StepperInput,
  Text,
} from '@hubspot/ui-extensions';

import type { FenetreRetribution } from '../../api/types.ts';
import { lienFicheContact } from '../../config.ts';
import { nomIntervenant } from '../../format.ts';
import type {
  ActionGenerationEnCours,
  LigneRetribution,
} from '../../hooks/useGeneration.ts';

/**
 * Pas du contrôle, si le serveur ne le sert pas : 1 point de pourcentage, comme l'exige GEN-08.
 * Le serveur sert la même valeur ; ce repli évite un pas nul qui figerait le contrôle.
 */
const PAS_DEFAUT = 1;

interface ProprietesFenetreRetribution {
  fenetre: FenetreRetribution;
  lignes: LigneRetribution[];
  /** Des saisies attendent d'être enregistrées : la génération ne part pas avant. */
  tauxNonEnregistres: boolean;
  actionEnCours: ActionGenerationEnCours | null;
  portalId: number;
  /** Noms lus dans HubSpot, par identifiant de contact ; un contact absent garde son identifiant. */
  nomsIntervenants: ReadonlyMap<string, string>;
  onReglerTaux: (hubspotContactId: string, tauxPourcent: number) => void;
  onEnregistrer: () => void;
}

export function FenetreRetributionCarte({
  fenetre,
  lignes,
  tauxNonEnregistres,
  actionEnCours,
  portalId,
  nomsIntervenants,
  onReglerTaux,
  onEnregistrer,
}: ProprietesFenetreRetribution) {
  const occupe = actionEnCours !== null;

  return (
    <Flex direction="column" gap="small">
      <Flex direction="column" gap="flush">
        <Text format={{ fontWeight: 'demibold' }}>
          Rétribution des intervenants
        </Text>
        <Text variant="microcopy">
          Pourcentage du prix du JEH facturé au client, réglé par pas de{' '}
          {fenetre.pas_pourcent ?? PAS_DEFAUT} %.
        </Text>
      </Flex>

      {lignes.length === 0 ? (
        <Text variant="microcopy">
          Aucun intervenant sur cette étude : rafraîchissez la synchro, puis
          rouvrez cette fenêtre.
        </Text>
      ) : (
        lignes.map((ligne) => (
          <Flex key={ligne.hubspot_contact_id} direction="column" gap="flush">
            <StepperInput
              label={nomIntervenant(
                nomsIntervenants.get(ligne.hubspot_contact_id),
                ligne.hubspot_contact_id,
              )}
              name={`taux-${ligne.hubspot_contact_id}`}
              value={ligne.valeur ?? undefined}
              min={0}
              max={100}
              precision={0}
              stepSize={fenetre.pas_pourcent ?? PAS_DEFAUT}
              readOnly={occupe}
              description={
                ligne.nb_jeh === null
                  ? 'Taux en %'
                  : `Taux en % · ${ligne.nb_jeh} JEH`
              }
              onChange={(valeur) => {
                onReglerTaux(ligne.hubspot_contact_id, valeur);
              }}
            />
            <Flex direction="row" gap="small" align="center" wrap="wrap">
              <Link
                href={{
                  url: lienFicheContact(portalId, ligne.hubspot_contact_id),
                  external: true,
                }}
              >
                Ouvrir la fiche contact
              </Link>
              {ligne.inhabituel ? (
                <Text variant="microcopy" format={{ fontWeight: 'demibold' }}>
                  Taux inhabituel
                </Text>
              ) : null}
            </Flex>
          </Flex>
        ))
      )}

      {/* Phrase rédigée par le serveur, affichée une fois : la barre latérale est étroite. */}
      {lignes.some((ligne) => ligne.inhabituel) &&
      fenetre.message_inhabituel ? (
        <Alert title="Taux inhabituel" variant="warning">
          {fenetre.message_inhabituel}
        </Alert>
      ) : null}

      {lignes.length > 0 ? (
        <Flex direction="column" gap="flush">
          <LoadingButton
            variant="secondary"
            size="sm"
            disabled={occupe || !tauxNonEnregistres}
            loading={actionEnCours === 'retribution'}
            onClick={onEnregistrer}
          >
            Enregistrer les taux
          </LoadingButton>
          {tauxNonEnregistres ? (
            <Text variant="microcopy">
              Enregistrez les taux avant de générer.
            </Text>
          ) : null}
        </Flex>
      ) : null}
    </Flex>
  );
}
