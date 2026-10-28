/**
 * Onglet « Trésorerie » de la carte d'étude (HUB-02, HUB-11) : les frais de l'étude, saisis en
 * place, puis les documents de trésorerie (FA, FI, FS…).
 *
 * Frais de gestion et éco-participation : chacun en % du prix total signé ou en euros, avec son
 * équivalent dans l'autre unité pendant la saisie, figés en euros à l'enregistrement (§5.4.4). Lus
 * à l'affichage de l'onglet (`EtudeMilieu`), précédés d'une synchronisation côté serveur. Une
 * écriture : rien n'en est rendu à qui ne peut pas écrire.
 *
 * Aucune génération de facture, et il n'y en aura pas : Pennylane les produit (§6.5, INT-07).
 */

import {
  Button,
  CurrencyInput,
  Divider,
  Flex,
  Heading,
  LoadingButton,
  LoadingSpinner,
  NumberInput,
  Text,
  ToggleGroup,
} from '@hubspot/ui-extensions';

import type { ModeFrais } from '../../api/client.ts';
import type { DocumentCarte } from '../../api/types.ts';
import { AlerteErreur } from '../../components/erreurs.tsx';
import { ESPACE_ENTRE_SECTIONS } from '../../components/Section.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import { formaterMontant, formaterPourcentage } from '../../format.ts';
import {
  CLES_FRAIS,
  type CleFrais,
  type EtatFrais,
} from '../../hooks/useFrais.ts';
import { AlerteExport } from '../Communs.tsx';
import { TableauDocuments } from '../documents/TableauDocuments.tsx';
import { EtatVide } from '../../components/EtatVide.tsx';

const LIBELLES: Record<CleFrais, string> = {
  frais_gestion: 'Frais de gestion',
  eco_participation: 'Éco-participation',
};

const OPTIONS_MODE = [
  { label: '%', value: 'pourcentage' },
  { label: '€', value: 'montant' },
];

function SaisieFrais({ cle, frais }: { cle: CleFrais; frais: EtatFrais }) {
  const saisie = frais.saisies?.[cle];
  if (!saisie || !frais.apercu) return null;

  // HUB-11 — l'équivalent dans l'autre unité, calculé comme le serveur le calculera.
  const montant = frais.apercu.montants[cle];
  const total = frais.apercu.prixTotal;
  let equivalent: string | undefined;
  if (saisie.mode === 'pourcentage') {
    equivalent =
      montant === null ? undefined : `Soit ${formaterMontant(montant)}`;
  } else if (montant !== null && total) {
    equivalent = `Soit ${formaterPourcentage((montant / total) * 100)} du prix total`;
  }
  const occupe = frais.actionEnCours !== null;
  const surValeur = (valeur: number) => {
    frais.changerValeur(cle, Number.isFinite(valeur) ? valeur : null);
  };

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
          frais.changerMode(cle, valeur as ModeFrais);
        }}
      />
      {saisie.mode === 'pourcentage' ? (
        <NumberInput
          label="En % du prix total"
          name={`pourcentage-${cle}`}
          testId={`frais-${cle}`}
          value={saisie.valeur ?? undefined}
          min={0}
          max={99.99}
          precision={2}
          readOnly={occupe}
          description={equivalent}
          onChange={surValeur}
        />
      ) : (
        <CurrencyInput
          label="En euros"
          name={`montant-${cle}`}
          testId={`frais-${cle}`}
          currency="EUR"
          value={saisie.valeur ?? undefined}
          min={0}
          precision={2}
          readOnly={occupe}
          description={equivalent}
          onChange={surValeur}
        />
      )}
    </Flex>
  );
}

function FraisEtude({
  frais,
  onRelire,
}: {
  frais: EtatFrais;
  onRelire: () => void;
}) {
  const servis = frais.frais;
  return (
    <Flex direction="column" gap="small">
      <Heading>Frais de l’étude</Heading>

      {frais.actionEnCours === 'lecture' ? (
        <LoadingSpinner
          label="Lecture des frais…"
          size="extra-small"
          showLabel
        />
      ) : null}

      {servis && frais.apercu ? (
        <Flex direction="column" gap="small">
          <Text variant="microcopy">
            {servis.prix_sans_frais === null
              ? 'Prix de l’étude inconnu : saisissez les frais en euros.'
              : `Prix sans frais : ${formaterMontant(servis.prix_sans_frais)}${
                  frais.apercu.prixTotal === null
                    ? ''
                    : ` · prix total signé : ${formaterMontant(frais.apercu.prixTotal)}`
                }`}
          </Text>
          <Flex direction="row" gap="large" wrap="wrap">
            {CLES_FRAIS.map((cle) => (
              <SaisieFrais key={cle} cle={cle} frais={frais} />
            ))}
          </Flex>
          <Flex direction="row">
            <LoadingButton
              variant="primary"
              size="sm"
              testId="enregistrer-frais"
              disabled={!frais.enregistrable || frais.actionEnCours !== null}
              loading={frais.actionEnCours === 'enregistrement'}
              onClick={() => {
                void frais.enregistrer();
              }}
            >
              Enregistrer les frais
            </LoadingButton>
          </Flex>
        </Flex>
      ) : null}

      {frais.erreur ? <AlerteErreur erreur={frais.erreur} /> : null}
      {/* Sans frais servis, l'échec est celui de la lecture : rien à enregistrer avant elle. */}
      {frais.erreur && servis === null ? (
        <Flex direction="row">
          <Button
            variant="secondary"
            size="sm"
            testId="relire-frais"
            onClick={onRelire}
          >
            Réessayer
          </Button>
        </Flex>
      ) : null}
    </Flex>
  );
}

export function OngletTresorerie({
  documents,
  frais,
  onRelire,
}: {
  documents: DocumentCarte[];
  frais: EtatFrais;
  /** Relance la lecture des frais après son échec. */
  onRelire: () => void;
}) {
  const { ecritureOuverte } = useEtude();
  return (
    <Flex direction="column" gap={ESPACE_ENTRE_SECTIONS}>
      <AlerteExport onglet="tresorerie" />
      {/* Emplacement d'actions de l'onglet (§7.1), sans action de génération (§6.5, INT-07).
          TODO(Lot 3 — §7.4) : formulaire de demande liée à la trésorerie, adossé aux **devis
          HubSpot** existants (la gestion des devis reste native à HubSpot, §3.3). */}
      {ecritureOuverte ? (
        <>
          <FraisEtude frais={frais} onRelire={onRelire} />
          <Divider distance="flush" />
        </>
      ) : null}

      <Flex direction="column" gap="small">
        <Heading>Documents de trésorerie</Heading>
        <TableauDocuments
          documents={documents}
          colonneMenu={false}
          testId="documents-tresorerie"
          vide={
            <EtatVide
              image="productsShoppingCart"
              message="Aucun document de trésorerie."
            />
          }
        />
      </Flex>
    </Flex>
  );
}
