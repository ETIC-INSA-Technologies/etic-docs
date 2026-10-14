/**
 * Frais de l'étude (§5.4.4) : frais de gestion et éco-participation, chacun saisi **en % du prix
 * total signé** ou **en euros**, puis figés en euros dans le suivi de l'étude.
 *
 * Un bouton de l'emplacement d'actions de « Documents d'étude » ouvre une fenêtre (`Modal`) : les
 * documents commerciaux et contractuels sont ceux qui impriment ces frais. Pendant la saisie,
 * chaque frais affiche ce qu'il vaudra dans l'autre unité, calculé comme le serveur le calculera.
 *
 * Écriture : masquée à un `eticdocs.read` et retirée tant qu'une incohérence est ouverte (§7.1,
 * §5.1.1) — c'est l'appelant qui en décide.
 */

import {
  Button,
  CurrencyInput,
  Flex,
  LoadingButton,
  LoadingSpinner,
  Modal,
  ModalBody,
  ModalFooter,
  NumberInput,
  Text,
  ToggleGroup,
  useExtensionActions,
} from '@hubspot/ui-extensions';

import type { ModeFrais } from '../../api/client.ts';
import {
  useFrais,
  type CleFrais,
  type EtatFrais,
} from '../../hooks/useFrais.ts';
import type { EmplacementCarte } from '../../extension.ts';
import { formaterMontant, formaterPourcentage } from '../../format.ts';
import { AlerteErreur } from '../erreurs.tsx';

const ID_FENETRE = 'etic-docs-frais';

const LIBELLES: Record<CleFrais, string> = {
  frais_gestion: 'Frais de gestion',
  eco_participation: 'Éco-participation',
};

const OPTIONS_MODE = [
  { label: '%', value: 'pourcentage' },
  { label: '€', value: 'montant' },
];

function LigneFrais({
  cle,
  etat,
  occupe,
}: {
  cle: CleFrais;
  etat: EtatFrais;
  occupe: boolean;
}) {
  const saisie = etat.saisies?.[cle];
  if (!saisie || !etat.frais || !etat.apercu) return null;

  const montant = etat.apercu.montants[cle];
  const total = etat.apercu.prixTotal;
  let equivalent = '';
  if (saisie.mode === 'pourcentage') {
    equivalent = montant === null ? '' : `Soit ${formaterMontant(montant)}`;
  } else if (montant !== null && total) {
    equivalent = `Soit ${formaterPourcentage((montant / total) * 100)} du prix total`;
  }
  const description = [
    equivalent,
    `Défaut : ${formaterPourcentage(etat.frais[cle].pourcentage_defaut)}`,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <Flex direction="column" gap="extra-small">
      <ToggleGroup
        toggleType="radioButtonList"
        name={`mode-${cle}`}
        label={LIBELLES[cle]}
        inline
        options={OPTIONS_MODE}
        value={saisie.mode}
        onChange={(valeur) => {
          etat.changerMode(cle, valeur as ModeFrais);
        }}
      />
      {saisie.mode === 'pourcentage' ? (
        <NumberInput
          label={`${LIBELLES[cle]} en % du prix total`}
          name={`pourcentage-${cle}`}
          value={saisie.valeur ?? undefined}
          min={0}
          max={99.99}
          precision={2}
          readOnly={occupe}
          description={description}
          onChange={(valeur) => {
            etat.changerValeur(cle, Number.isFinite(valeur) ? valeur : null);
          }}
        />
      ) : (
        <CurrencyInput
          label={`${LIBELLES[cle]} en euros`}
          name={`montant-${cle}`}
          currency="EUR"
          value={saisie.valeur ?? undefined}
          min={0}
          precision={2}
          readOnly={occupe}
          description={description}
          onChange={(valeur) => {
            etat.changerValeur(cle, Number.isFinite(valeur) ? valeur : null);
          }}
        />
      )}
    </Flex>
  );
}

export function ActionFrais({
  hubspotDealId,
  onRafraichirContexte,
}: {
  hubspotDealId: string;
  /** Relit le contexte de la carte : appelée à la fermeture après un refus pour incohérence. */
  onRafraichirContexte: () => void;
}) {
  const etat = useFrais(hubspotDealId);
  // Seul `closeOverlay` referme la fenêtre : le second argument des `onClick`
  // (`reactions.closeModal`) est sans effet sur la plateforme 2026.03.
  const { closeOverlay } = useExtensionActions<EmplacementCarte>();
  const { frais, apercu, actionEnCours } = etat;
  const occupe = actionEnCours !== null;

  return (
    <Button
      variant="secondary"
      size="sm"
      overlay={
        <Modal
          id={ID_FENETRE}
          title="Frais de l’étude"
          width="md"
          // Relu à chaque ouverture : le prix de l'étude a pu changer dans HubSpot.
          onOpen={etat.ouvrir}
          // Relu à la fermeture, pas au refus : le bandeau d'incohérence retire ce bouton, et
          // avec lui la fenêtre encore ouverte qui affiche le refus.
          onClose={() => {
            if (etat.refusIncoherence) {
              onRafraichirContexte();
            }
          }}
        >
          <ModalBody>
            <Flex direction="column" gap="small">
              {actionEnCours === 'lecture' ? (
                <LoadingSpinner
                  label="Lecture des frais de l’étude…"
                  size="extra-small"
                  showLabel
                />
              ) : null}

              {frais && apercu ? (
                <Flex direction="column" gap="small">
                  <Text variant="microcopy">
                    {frais.prix_sans_frais === null
                      ? 'Prix de l’étude inconnu : saisissez les frais en euros.'
                      : `Prix sans frais : ${formaterMontant(frais.prix_sans_frais)}${
                          apercu.prixTotal === null
                            ? ''
                            : ` · prix total signé : ${formaterMontant(apercu.prixTotal)}`
                        }`}
                  </Text>
                  <LigneFrais cle="frais_gestion" etat={etat} occupe={occupe} />
                  <LigneFrais
                    cle="eco_participation"
                    etat={etat}
                    occupe={occupe}
                  />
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
              Enregistrer les frais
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
      Frais
    </Button>
  );
}
