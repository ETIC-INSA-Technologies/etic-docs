/**
 * Onglet « Trésorerie » de la carte d'étude (HUB-02, HUB-11) : les frais de l'étude, saisis en
 * place, puis les documents de trésorerie (FA, FI, FS…).
 *
 * Frais de gestion et éco-participation : la **règle** de chacun (§15.39), en % du montant total
 * ou en euros, avec son équivalent dans l'autre unité pendant la saisie (§5.4.4). HubSpot est le
 * seul stockage des montants : lus dans la transaction à l'affichage de l'onglet (`EtudeMilieu`),
 * après une synchronisation côté serveur, ils y sont écrits en euros à l'enregistrement — frais,
 * montant total sans frais tiré du phasage, montant total —, et la règle enregistrée s'applique
 * d'elle-même à chaque import du phasage. La saisie part de la règle effective servie.
 * L'enregistrement fait relire le contexte : le bandeau des incohérences suit. Une écriture :
 * rien n'en est rendu à qui ne peut pas écrire.
 *
 * Puis l'acompte et le type de client de l'étude (GEN-18, GEN-14), les réglages des fenêtres de
 * la génération : ils valent pour l'étude, pas pour un document.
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

import { refusDeType, type ModeFrais } from '../../api/client.ts';
import { TYPE_PRIX_INCONNU, type DocumentCarte } from '../../api/types.ts';
import { AlerteErreur } from '../../components/erreurs.tsx';
import { ESPACE_ENTRE_SECTIONS } from '../../components/Section.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import { formaterMontant, formaterPourcentage } from '../../format.ts';
import {
  CLES_FRAIS,
  type CleFrais,
  type EtatFrais,
} from '../../hooks/useFrais.ts';
import type { EtatAcompteClient } from '../../hooks/useAcompteClient.ts';
import {
  DemandeAcompte,
  DemandeTypeClient,
} from '../../components/generation/Demandes.tsx';
import { AlerteExport } from '../Communs.tsx';
import { TableauDocuments } from '../documents/TableauDocuments.tsx';
import { EtatVide } from '../../components/EtatVide.tsx';

export const LIBELLES: Record<CleFrais, string> = {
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
    equivalent = `Soit ${formaterPourcentage((montant / total) * 100)} du montant total`;
  }
  const occupe = frais.actionEnCours !== null;
  const servi = frais.frais?.[cle];
  // Sans règle enregistrée, d'où vient celle qui s'applique : la provenance servie.
  let origine: string | null = null;
  if (servi?.regle.provenance === 'hubspot') {
    origine = 'Montant saisi dans HubSpot, gardé tel quel.';
  } else if (servi?.regle.provenance === 'defaut') {
    origine = `Défaut des Paramètres (${formaterPourcentage(servi.pourcentage_defaut)}).`;
  }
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
          label="En % du montant total"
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
      {origine ? (
        <Text variant="microcopy" testId={`origine-${cle}`}>
          {origine}
        </Text>
      ) : null}
    </Flex>
  );
}

function FraisEtude({
  frais,
  onRelire,
  onOuvrirAnalyse,
}: {
  frais: EtatFrais;
  onRelire: () => void;
  onOuvrirAnalyse: (() => void) | null;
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
          <Text variant="microcopy" testId="regles-frais">
            Ces règles s’appliquent automatiquement à chaque analyse appliquée :
            ETIC Docs écrit alors dans HubSpot le montant total sans frais, les
            frais et le montant total. « Enregistrer » les y écrit tout de
            suite.
          </Text>
          <Text testId="montant-sans-frais">
            {servis.prix_sans_frais === null
              ? 'Montant total sans frais inconnu : appliquez l’analyse d’un document, ou saisissez les frais en euros.'
              : `Montant total sans frais : ${formaterMontant(servis.prix_sans_frais)} (${
                  servis.source_prix_sans_frais === 'phasage'
                    ? 'tiré de l’analyse'
                    : 'saisi dans HubSpot'
                })`}
          </Text>
          <Flex direction="row" gap="large" wrap="wrap">
            {CLES_FRAIS.map((cle) => (
              <SaisieFrais key={cle} cle={cle} frais={frais} />
            ))}
          </Flex>
          <Text testId="montants-frais">
            {`${CLES_FRAIS.map((cle) => {
              const montant = frais.apercu?.montants[cle] ?? null;
              return `${LIBELLES[cle]} : ${montant === null ? '—' : formaterMontant(montant)}`;
            }).join(' · ')} · Montant total : ${
              frais.apercu.prixTotal === null
                ? '—'
                : formaterMontant(frais.apercu.prixTotal)
            }`}
          </Text>
          <Text variant="microcopy" testId="montant-hubspot">
            {`Montant actuel dans HubSpot : ${
              servis.montant_transaction === null
                ? 'non renseigné'
                : formaterMontant(servis.montant_transaction)
            }`}
          </Text>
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
      {/* Un pourcentage d'un montant total inconnu : l'analyse le donne. */}
      {onOuvrirAnalyse && refusDeType(frais.erreur, TYPE_PRIX_INCONNU) ? (
        <Flex direction="row">
          <Button
            variant="secondary"
            size="sm"
            testId="ouvrir-analyse-frais"
            onClick={onOuvrirAnalyse}
          >
            Ouvrir l’analyse
          </Button>
        </Flex>
      ) : null}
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

/**
 * L'acompte et le type de client de l'étude (GEN-18, GEN-14) : les réglages des fenêtres de la
 * génération, sans document à générer. Chaque saisie repart de l'état relu après son
 * enregistrement (`key`).
 */
function AcompteEtClient({
  etat,
  onRelire,
}: {
  etat: EtatAcompteClient;
  onRelire: () => void;
}) {
  const { lu, actionEnCours } = etat;
  const { rafraichirContexte } = useEtude();
  const occupe = actionEnCours !== null;
  // L'écriture a resynchronisé l'étude : le contexte relu remet le bandeau à jour.
  const puisRelire = (enregistrement: Promise<boolean>) => {
    void enregistrement.then((ecrit) => {
      if (ecrit) rafraichirContexte();
    });
  };
  return (
    <Flex direction="column" gap="small">
      <Heading>Acompte et client</Heading>
      {actionEnCours === 'lecture' ? (
        <LoadingSpinner
          label="Lecture de l’acompte…"
          size="extra-small"
          showLabel
        />
      ) : null}
      {lu ? (
        <Flex direction="column" gap="small">
          <DemandeTypeClient
            demande={lu.type_client}
            occupe={occupe}
            onChoisir={(typeClient) => {
              puisRelire(etat.enregistrerTypeClient(typeClient));
            }}
          />
          <DemandeAcompte
            // Le choix servi, sans ses montants : une relecture qui ne change que le total
            // garde la saisie en cours.
            key={`${lu.acompte.actif}|${lu.acompte.pourcentage}|${lu.acompte.enregistre}`}
            demande={lu.acompte}
            occupe={occupe}
            enregistrement={actionEnCours === 'acompte'}
            onEnregistrer={(actif, pourcentage) => {
              puisRelire(etat.enregistrerAcompte(actif, pourcentage));
            }}
          />
        </Flex>
      ) : null}
      {etat.erreur ? <AlerteErreur erreur={etat.erreur} /> : null}
      {etat.erreur && lu === null ? (
        <Flex direction="row">
          <Button
            variant="secondary"
            size="sm"
            testId="relire-acompte-client"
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
  acompteClient,
  onRelireAcompteClient,
  onOuvrirAnalyse,
}: {
  documents: DocumentCarte[];
  frais: EtatFrais;
  /** Relance la lecture des frais après son échec. */
  onRelire: () => void;
  /** Ouvre l'onglet Analyse ; `null` quand le phasage est fermé. */
  onOuvrirAnalyse: (() => void) | null;
  acompteClient: EtatAcompteClient;
  /** Relance la lecture de l'acompte et du type de client après son échec. */
  onRelireAcompteClient: () => void;
}) {
  const { ecritureOuverte, generationOuverte } = useEtude();
  return (
    <Flex direction="column" gap={ESPACE_ENTRE_SECTIONS}>
      <AlerteExport onglet="tresorerie" />
      {/* Emplacement d'actions de l'onglet (§7.1), sans action de génération (§6.5, INT-07).
          TODO(Lot 3 — §7.4) : formulaire de demande liée à la trésorerie, adossé aux **devis
          HubSpot** existants (la gestion des devis reste native à HubSpot, §3.3). */}
      {ecritureOuverte ? (
        <>
          <FraisEtude
            frais={frais}
            onRelire={onRelire}
            onOuvrirAnalyse={onOuvrirAnalyse}
          />
          <Divider distance="flush" />
        </>
      ) : null}
      {/* Ouverts comme les fenêtres de génération : un phasage incohérent seul ne les ferme
          pas (MET-10). */}
      {generationOuverte ? (
        <>
          <AcompteEtClient
            etat={acompteClient}
            onRelire={onRelireAcompteClient}
          />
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
