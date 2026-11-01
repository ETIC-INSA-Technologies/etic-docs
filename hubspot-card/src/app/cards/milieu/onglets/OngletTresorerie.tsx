/**
 * Onglet « Trésorerie » de la carte d'étude (HUB-02, HUB-11) : les frais de l'étude, saisis en
 * place, puis les documents de trésorerie (FA, FI, FS…).
 *
 * Frais de gestion et éco-participation : chacun en % du prix total signé ou en euros, avec son
 * équivalent dans l'autre unité pendant la saisie (§5.4.4). HubSpot est leur seul stockage : lus
 * dans la transaction à l'affichage de l'onglet (`EtudeMilieu`), après une synchronisation côté
 * serveur, ils y sont écrits en euros à l'enregistrement, avec le montant de la transaction
 * recalculé. Un frais absent de HubSpot est pré-rempli avec le pourcentage par défaut, sans rien
 * écrire. L'enregistrement fait relire le contexte : le bandeau des incohérences suit. Une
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
  const servi = frais.frais?.[cle];
  // Absent de HubSpot : la saisie part du pourcentage par défaut des Paramètres.
  const preRempli =
    servi !== undefined &&
    servi.montant === null &&
    saisie.mode === 'pourcentage' &&
    saisie.valeur === servi.pourcentage_defaut;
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
      {servi !== undefined && servi.montant === null ? (
        <Text variant="microcopy" testId={`absent-${cle}`}>
          {preRempli
            ? `Absent de HubSpot : pré-rempli à ${formaterPourcentage(servi.pourcentage_defaut)} (défaut des Paramètres), rien n’est écrit avant l’enregistrement.`
            : 'Absent de HubSpot : rien n’est écrit avant l’enregistrement.'}
        </Text>
      ) : null}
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
  const { rafraichirContexte } = useEtude();
  // L'écriture change le montant de la transaction : le contexte relu remet le bandeau des
  // incohérences à jour (un montant incohérent levé, ou apparu).
  const enregistrer = async () => {
    if (await frais.enregistrer()) {
      rafraichirContexte();
    }
  };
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
            L’enregistrement écrit dans la transaction HubSpot les deux frais et
            son montant recalculé (prix sans frais + frais).
          </Text>
          <Text variant="microcopy" testId="montants-frais">
            {servis.prix_sans_frais === null
              ? 'Prix de l’étude inconnu (frais à saisir en euros)'
              : `Prix sans frais : ${formaterMontant(servis.prix_sans_frais)}`}
            {` · montant actuel dans HubSpot : ${
              servis.montant_transaction === null
                ? 'non renseigné'
                : formaterMontant(servis.montant_transaction)
            }`}
            {frais.apercu.prixTotal === null
              ? ''
              : ` · montant à écrire : ${formaterMontant(frais.apercu.prixTotal)} (prix total signé)`}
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
                void enregistrer();
              }}
            >
              Enregistrer dans HubSpot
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
