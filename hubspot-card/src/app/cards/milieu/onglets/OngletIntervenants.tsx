/**
 * Onglet « Intervenants » de la carte d'étude (HUB-03, HUB-09, HUB-12) : un tableau des
 * intervenants de l'étude — fiche contact, JEH, taux de rétribution, documents — avec, sur chaque
 * ligne, la génération de son document (le RM, type imposé quand il est seul).
 *
 * Les taux se règlent **en place** (GEN-08, HUB-12) : une colonne pré-remplie, un pas de 1 %, un
 * seul « Enregistrer les taux » pour les taux modifiés. Ils sont lus à l'affichage de l'onglet
 * (`EtudeMilieu`), précédés d'une synchronisation côté serveur ; un taux inhabituel avertit sans
 * bloquer. Le réglage est une écriture : la colonne n'existe pas pour qui ne peut pas écrire.
 */

import {
  Alert,
  Button,
  Flex,
  Link,
  LoadingButton,
  LoadingSpinner,
  StepperInput,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Text,
} from '@hubspot/ui-extensions';
import { useMemo } from 'react';

import { CIBLE_INTERVENANT, type IntervenantCarte } from '../../api/types.ts';
import { AlerteErreur } from '../../components/erreurs.tsx';
import { EtatVide } from '../../components/EtatVide.tsx';
import { lienFicheContact } from '../../config.ts';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import { nomIntervenant } from '../../format.ts';
import type {
  EtatRetribution,
  LigneRetribution,
} from '../../hooks/useRetribution.ts';
import { AlerteExport } from '../Communs.tsx';
import { DocumentsCompacts } from '../documents/TableauDocuments.tsx';
import { BoutonNouveauDocument } from '../generation/FenetreUnique.tsx';

const SANS_INTERVENANT =
  'Aucun intervenant sur cette étude. Associez-les à la transaction dans ' +
  'HubSpot, puis rafraîchissez la synchro.';

/**
 * Largeur de la colonne des taux, en pixels : le champ à flèches remplit sa cellule, et ses marges
 * et ses flèches en prennent l'essentiel. Elle n'est tenue que si aucune colonne n'est en `max` :
 * une colonne à 100 % ramène les autres à leur minimum, qui coupait `55`.
 */
const LARGEUR_TAUX = 120;

interface ProprietesOngletIntervenants {
  intervenants: IntervenantCarte[];
  retribution: EtatRetribution;
  /** Relance la lecture des taux après son échec. */
  onRelire: () => void;
}

function CelluleTaux({
  ligne,
  retribution,
}: {
  ligne: LigneRetribution | undefined;
  retribution: EtatRetribution;
}) {
  if (ligne === undefined || retribution.fenetre === null) {
    return retribution.actionEnCours === 'lecture' ? (
      <LoadingSpinner label="Lecture des taux…" size="extra-small" />
    ) : (
      <Text variant="microcopy">—</Text>
    );
  }
  return (
    <StepperInput
      // L'en-tête de colonne nomme le champ ; la ligne, l'intervenant.
      label=""
      name={`taux-${ligne.hubspot_contact_id}`}
      testId={`taux-${ligne.hubspot_contact_id}`}
      value={ligne.valeur ?? undefined}
      min={0}
      max={100}
      precision={0}
      stepSize={retribution.fenetre.pas_pourcent}
      readOnly={retribution.actionEnCours !== null}
      onChange={(valeur) => {
        retribution.reglerTaux(ligne.hubspot_contact_id, valeur);
      }}
    />
  );
}

export function OngletIntervenants({
  intervenants,
  retribution,
  onRelire,
}: ProprietesOngletIntervenants) {
  const { portalId, ecritureOuverte, typesPour, nomsIntervenants } = useEtude();
  const types = typesPour(CIBLE_INTERVENANT);
  const reglage = ecritureOuverte && intervenants.length > 0;

  const lignesTaux = useMemo(
    () =>
      new Map(
        retribution.lignes.map((ligne) => [ligne.hubspot_contact_id, ligne]),
      ),
    [retribution.lignes],
  );

  if (intervenants.length === 0) {
    return <EtatVide image="contacts" message={SANS_INTERVENANT} />;
  }

  const inhabituels = reglage
    ? retribution.lignes
        .filter((ligne) => ligne.inhabituel)
        .map((ligne) =>
          nomIntervenant(
            nomsIntervenants.get(ligne.hubspot_contact_id),
            ligne.hubspot_contact_id,
          ),
        )
    : [];

  return (
    <Flex direction="column" gap="medium">
      <AlerteExport onglet="intervenants" />

      <Table bordered={false} density="condensed" testId="intervenants">
        <TableHead>
          <TableRow>
            <TableHeader width="min">Intervenant</TableHeader>
            <TableHeader width="min">JEH</TableHeader>
            {reglage ? (
              <TableHeader width={LARGEUR_TAUX}>Taux (%)</TableHeader>
            ) : null}
            <TableHeader width="auto">Documents</TableHeader>
            {types.length > 0 ? <TableHeader width="min"> </TableHeader> : null}
          </TableRow>
        </TableHead>
        <TableBody>
          {intervenants.map((intervenant) => {
            const id = intervenant.hubspot_contact_id;
            const nom = nomIntervenant(intervenant.nom, id);
            return (
              <TableRow key={id}>
                <TableCell width="min">
                  <Link
                    href={{
                      url: lienFicheContact(portalId, id),
                      external: true,
                    }}
                  >
                    {nom}
                  </Link>
                </TableCell>
                <TableCell width="min">
                  {/* Pas de JEH connus : un zéro se lirait comme une répartition nulle. */}
                  <Text>
                    {intervenant.nb_jeh === null ? '—' : intervenant.nb_jeh}
                  </Text>
                </TableCell>
                {reglage ? (
                  <TableCell width={LARGEUR_TAUX}>
                    <CelluleTaux
                      ligne={lignesTaux.get(id)}
                      retribution={retribution}
                    />
                  </TableCell>
                ) : null}
                <TableCell width="auto">
                  <DocumentsCompacts documents={intervenant.documents} />
                </TableCell>
                {types.length > 0 ? (
                  <TableCell width="min">
                    <BoutonNouveauDocument
                      types={types}
                      testId={`nouveau-intervenant-${id}`}
                      cible={{
                        cle: `intervenant-${id}`,
                        pour: nom,
                        hubspotContactId: id,
                        livrableId: null,
                        documentParentId: null,
                      }}
                    />
                  </TableCell>
                ) : null}
              </TableRow>
            );
          })}
        </TableBody>
      </Table>

      {reglage ? (
        <Flex direction="column" gap="small">
          {/* Un seul avertissement, qui nomme les intervenants : la phrase, rédigée par le
              serveur, vaut pour tous. */}
          {inhabituels.length > 0 && retribution.fenetre ? (
            <Alert
              title={`Taux inhabituel : ${inhabituels.join(', ')}`}
              variant="warning"
            >
              {retribution.fenetre.message_inhabituel}
            </Alert>
          ) : null}
          {retribution.erreur ? (
            <AlerteErreur erreur={retribution.erreur} />
          ) : null}
          {/* Sans taux servis, l'échec est celui de la lecture : rien à enregistrer avant elle. */}
          {retribution.erreur && retribution.fenetre === null ? (
            <Flex direction="row">
              <Button
                variant="secondary"
                size="sm"
                testId="relire-taux"
                onClick={onRelire}
              >
                Réessayer
              </Button>
            </Flex>
          ) : null}
          <Flex direction="row">
            <LoadingButton
              variant="primary"
              size="sm"
              testId="enregistrer-taux"
              disabled={
                !retribution.enregistrable || retribution.actionEnCours !== null
              }
              loading={retribution.actionEnCours === 'enregistrement'}
              onClick={() => {
                void retribution.enregistrer();
              }}
            >
              Enregistrer les taux
            </LoadingButton>
          </Flex>
        </Flex>
      ) : null}
    </Flex>
  );
}
