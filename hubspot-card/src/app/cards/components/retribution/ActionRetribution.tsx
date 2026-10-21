/**
 * Rétribution des intervenants (GEN-08) : la part du prix du JEH facturé au client qui revient à
 * chaque intervenant.
 *
 * Un bouton de l'emplacement d'actions de « Gestion intervenants » ouvre une fenêtre (`Modal`),
 * sur le modèle de « Frais » dans « Documents d'étude » : relue à chaque ouverture, un contrôle par
 * intervenant pré-rempli avec le taux enregistré, « Enregistrer » qui ne part qu'avec des taux
 * modifiés et referme la fenêtre sur un succès. C'est le **seul** endroit de la carte où le taux se
 * règle : un document qui l'imprime (RM, RMAV) le lit, et sa génération est refusée tant qu'il
 * n'est pas fixé — la donnée manquante renvoie ici.
 *
 * **CHA-02** — le SDK n'offre aucun curseur : chaque taux se règle par un `StepperInput`, au pas
 * servi (`pas_pourcent`), borné de 0 à 100 et sans décimale. Le libellé du champ dit ce qu'il
 * règle — « Taux de <nom> (%) » : rendu en gras par le SDK, un libellé réduit au nom se lisait
 * comme un sous-titre.
 *
 * **Les seuils viennent du serveur** (`seuil_usuel_min_pourcent`, `seuil_usuel_max_pourcent`) et
 * l'avertissement aussi (`message_inhabituel`) : aucun n'est écrit ici. Un taux hors seuils
 * **avertit sans bloquer** — il est inhabituel, pas invalide.
 *
 * **Chaque taux est nommé** (HUB-03) : le nom lu dans HubSpot par le serveur avec le contexte de
 * la carte, jamais stocké (MET-18), et le lien vers la fiche ; l'identifiant de contact à défaut.
 *
 * Écriture : masquée à un `eticdocs.read` et retirée tant qu'une incohérence est ouverte (§7.1,
 * §5.1.1) — c'est l'appelant qui en décide.
 */

import {
  Alert,
  Button,
  Flex,
  Link,
  LoadingButton,
  LoadingSpinner,
  Modal,
  ModalBody,
  ModalFooter,
  StepperInput,
  Text,
  useExtensionActions,
} from '@hubspot/ui-extensions';

import { lienFicheContact } from '../../config.ts';
import type { EmplacementCarte } from '../../extension.ts';
import { nomIntervenant } from '../../format.ts';
import { useRetribution } from '../../hooks/useRetribution.ts';
import { AlerteErreur } from '../erreurs.tsx';

const ID_FENETRE = 'etic-docs-retribution';

interface ProprietesActionRetribution {
  hubspotDealId: string;
  /** Identifiant du portail, pour les liens vers les fiches contact. */
  portalId: number;
  /** Noms lus dans HubSpot, par identifiant de contact ; un contact absent garde son identifiant. */
  nomsIntervenants: ReadonlyMap<string, string>;
  /** Relit le contexte de la carte : appelée à la fermeture après un refus pour incohérence. */
  onRafraichirContexte: () => void;
}

export function ActionRetribution({
  hubspotDealId,
  portalId,
  nomsIntervenants,
  onRafraichirContexte,
}: ProprietesActionRetribution) {
  const etat = useRetribution(hubspotDealId);
  // Seul `closeOverlay` referme la fenêtre : le second argument des `onClick`
  // (`reactions.closeModal`) est sans effet sur la plateforme 2026.03.
  const { closeOverlay } = useExtensionActions<EmplacementCarte>();
  const { fenetre, lignes, actionEnCours } = etat;
  const occupe = actionEnCours !== null;
  const nommer = (hubspotContactId: string) =>
    nomIntervenant(nomsIntervenants.get(hubspotContactId), hubspotContactId);
  const inhabituels = lignes
    .filter((ligne) => ligne.inhabituel)
    .map((ligne) => nommer(ligne.hubspot_contact_id));

  return (
    <Button
      variant="secondary"
      size="sm"
      overlay={
        <Modal
          id={ID_FENETRE}
          title="Rétribution des intervenants"
          width="md"
          // Relue à chaque ouverture : les intervenants ont pu changer dans HubSpot.
          onOpen={etat.ouvrir}
          // Relu à la fermeture, pas au refus : le bandeau d'incohérence retire ce bouton, et
          // avec lui la fenêtre encore ouverte qui affiche le refus.
          onClose={() => {
            if (etat.refusIncoherence) {
              onRafraichirContexte();
            }
            etat.fermer();
          }}
        >
          <ModalBody>
            <Flex direction="column" gap="small">
              {actionEnCours === 'lecture' ? (
                <LoadingSpinner
                  label="Lecture des taux de rétribution…"
                  size="extra-small"
                  showLabel
                />
              ) : null}

              {fenetre ? (
                <Flex direction="column" gap="small">
                  <Text variant="microcopy">
                    Pourcentage du prix du JEH facturé au client.
                  </Text>

                  {lignes.length === 0 ? (
                    <Text variant="microcopy">
                      Aucun intervenant sur cette étude : associez-les à la
                      transaction dans HubSpot, puis rouvrez cette fenêtre.
                    </Text>
                  ) : (
                    lignes.map((ligne) => (
                      <Flex
                        key={ligne.hubspot_contact_id}
                        direction="column"
                        gap="extra-small"
                      >
                        <StepperInput
                          label={`Taux de ${nommer(ligne.hubspot_contact_id)} (%)`}
                          name={`taux-${ligne.hubspot_contact_id}`}
                          value={ligne.valeur ?? undefined}
                          min={0}
                          max={100}
                          precision={0}
                          stepSize={fenetre.pas_pourcent}
                          readOnly={occupe}
                          description={
                            ligne.nb_jeh === null
                              ? undefined
                              : `${ligne.nb_jeh} JEH sur l’étude`
                          }
                          onChange={(valeur) => {
                            etat.reglerTaux(ligne.hubspot_contact_id, valeur);
                          }}
                        />
                        <Link
                          href={{
                            url: lienFicheContact(
                              portalId,
                              ligne.hubspot_contact_id,
                            ),
                            external: true,
                          }}
                        >
                          Ouvrir la fiche contact
                        </Link>
                      </Flex>
                    ))
                  )}

                  {/* Un seul avertissement, qui nomme les intervenants concernés : la phrase,
                      rédigée par le serveur, vaut pour tous. */}
                  {inhabituels.length > 0 ? (
                    <Alert
                      title={`Taux inhabituel : ${inhabituels.join(', ')}`}
                      variant="warning"
                    >
                      {fenetre.message_inhabituel}
                    </Alert>
                  ) : null}
                </Flex>
              ) : null}

              {etat.erreur ? <AlerteErreur erreur={etat.erreur} /> : null}
            </Flex>
          </ModalBody>
          <ModalFooter>
            <LoadingButton
              variant="primary"
              disabled={!etat.enregistrable || occupe}
              loading={actionEnCours === 'enregistrement'}
              onClick={async () => {
                // Ne se referme que sur un succès : un refus doit rester lisible.
                if (await etat.enregistrer()) {
                  closeOverlay(ID_FENETRE);
                }
              }}
            >
              Enregistrer les taux
            </LoadingButton>
            <Button
              variant="secondary"
              disabled={occupe}
              onClick={() => {
                closeOverlay(ID_FENETRE);
              }}
            >
              Annuler
            </Button>
          </ModalFooter>
        </Modal>
      }
    >
      Rétribution
    </Button>
  );
}
