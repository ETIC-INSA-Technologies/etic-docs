/**
 * Onglet « Intervenants » de la carte d'étude (HUB-03, HUB-09, HUB-12) : un tableau des
 * intervenants de l'étude — fiche contact, JEH, taux de rétribution, documents — avec, sur chaque
 * ligne, un menu « … » qui ouvre la génération de son document (le RM, type imposé quand il est
 * seul).
 *
 * Les taux se règlent **en place** (GEN-08, HUB-12) : une colonne pré-remplie, en % entiers, un
 * seul « Enregistrer les taux » pour les taux modifiés. Ils sont lus à l'affichage de l'onglet
 * (`EtudeMilieu`), précédés d'une synchronisation côté serveur ; un taux inhabituel avertit sans
 * bloquer. Le réglage est une écriture : la colonne n'existe pas pour qui ne peut pas écrire.
 *
 * Sous le tableau, le **canal Slack des intervenants** (HUB-14), si l'app Slack est configurée :
 * son lien, et « Canal Slack », qui le crée ou y invite qui manque — une écriture, proposée
 * comme les autres.
 */

import {
  Alert,
  AutoGrid,
  Button,
  Flex,
  Link,
  LoadingButton,
  LoadingSpinner,
  NumberInput,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Text,
} from '@hubspot/ui-extensions';
import { useMemo } from 'react';

import {
  CIBLE_INTERVENANT,
  type CanalSlack,
  type IntervenantCarte,
} from '../../api/types.ts';
import { Pastille } from '../../components/CellulesDocument.tsx';
import { AlerteErreur } from '../../components/erreurs.tsx';
import { EtatVide } from '../../components/EtatVide.tsx';
import { lienFicheContact } from '../../config.ts';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import { nomIntervenant, pluriel, varianteValidite } from '../../format.ts';
import type { EtatCanalSlack } from '../../hooks/useCanalSlack.ts';
import type {
  EtatRetribution,
  LigneRetribution,
} from '../../hooks/useRetribution.ts';
import { AlerteExport } from '../Communs.tsx';
import { DocumentsCompacts } from '../documents/TableauDocuments.tsx';
import { MenuNouveauDocument } from '../generation/FenetreUnique.tsx';

const SANS_INTERVENANT =
  'Aucun intervenant sur cette étude. Associez-les à la transaction dans ' +
  'HubSpot, puis rafraîchissez la synchro.';

/**
 * Largeur de la colonne des taux, en pixels. Elle n'est tenue que si aucune colonne n'est en
 * `max` : une colonne à 100 % ramène les autres à leur minimum.
 */
const LARGEUR_TAUX = 90;

/**
 * Largeur du champ du taux, de quoi lire `100` : sans largeur imposée, le `NumberInput` se réduit
 * à son minimum et ne montre que le premier chiffre de `55`. Le SDK ne lui en donne pas ; une
 * grille à colonne fixe la lui impose.
 */
const LARGEUR_CHAMP_TAUX = 64;

/** Largeur fixe de la colonne JEH : en `min`, elle prenait l'espace en trop. */
const LARGEUR_JEH = 48;

interface ProprietesOngletIntervenants {
  intervenants: IntervenantCarte[];
  retribution: EtatRetribution;
  /** Relance la lecture des taux après son échec. */
  onRelire: () => void;
  /** Canal Slack des intervenants ; `null` si l'app Slack n'est pas configurée (HUB-14). */
  canalSlack: EtatCanalSlack | null;
}

/** Bilan du dernier clic : le canal, qui y est entré, et qui inviter à la main. */
function BilanCanalSlack({ bilan }: { bilan: CanalSlack }) {
  const manques = bilan.introuvables.length + bilan.non_invites.length > 0;
  return (
    <Alert
      title={`#${bilan.nom} ${bilan.cree ? 'créé' : 'à jour'}`}
      variant={manques ? 'warning' : 'success'}
    >
      <Text>
        {bilan.invites > 0
          ? `${pluriel(bilan.invites, 'personne invitée', 'personnes invitées')}.`
          : 'Aucune nouvelle invitation.'}
        {bilan.deja_membres > 0
          ? ` ${pluriel(bilan.deja_membres, 'personne', 'personnes')} déjà dans le canal.`
          : ''}
      </Text>
      {bilan.introuvables.length > 0 ? (
        <Text>Introuvables dans Slack : {bilan.introuvables.join(', ')}.</Text>
      ) : null}
      {bilan.non_invites.length > 0 ? (
        <Text>
          Invitation refusée par Slack : {bilan.non_invites.join(', ')}.
        </Text>
      ) : null}
    </Alert>
  );
}

function SectionCanalSlack({
  canal,
  ouvert,
}: {
  canal: EtatCanalSlack;
  /** L'écriture est ouverte : le bouton est proposé. */
  ouvert: boolean;
}) {
  if (!ouvert && canal.lien === null) {
    return null;
  }
  return (
    <Flex direction="column" gap="small">
      <Flex direction="row" align="center" gap="medium" wrap="wrap">
        {ouvert ? (
          <LoadingButton
            variant="secondary"
            size="sm"
            testId="canal-slack"
            loading={canal.enCours}
            disabled={canal.enCours}
            onClick={canal.creer}
          >
            Canal Slack
          </LoadingButton>
        ) : null}
        {canal.lien !== null ? (
          <Link href={{ url: canal.lien, external: true }}>
            Ouvrir le canal Slack
          </Link>
        ) : null}
      </Flex>
      {canal.erreur ? <AlerteErreur erreur={canal.erreur} /> : null}
      {canal.bilan ? <BilanCanalSlack bilan={canal.bilan} /> : null}
    </Flex>
  );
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
    // Un champ simple : les flèches d'un `StepperInput` masquaient la valeur dans la colonne.
    <AutoGrid columnWidth={LARGEUR_CHAMP_TAUX}>
      <NumberInput
        // L'en-tête de colonne nomme le champ ; la ligne, l'intervenant.
        label=""
        name={`taux-${ligne.hubspot_contact_id}`}
        testId={`taux-${ligne.hubspot_contact_id}`}
        value={ligne.valeur ?? undefined}
        min={0}
        max={100}
        precision={0}
        readOnly={retribution.actionEnCours !== null}
        // `onChange` n'arrive qu'à la sortie du champ : sans `onInput`, « Enregistrer les taux »
        // resterait grisé au premier clic qui suit la frappe. La valeur en cours de frappe peut
        // être incomplète (d'où sa dépréciation) : `reglerTaux` la borne et ignore un champ vide.
        onInput={(valeur) => {
          retribution.reglerTaux(ligne.hubspot_contact_id, valeur);
        }}
        onChange={(valeur) => {
          retribution.reglerTaux(ligne.hubspot_contact_id, valeur);
        }}
      />
    </AutoGrid>
  );
}

export function OngletIntervenants({
  intervenants,
  retribution,
  onRelire,
  canalSlack,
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

  const sectionSlack = canalSlack ? (
    <SectionCanalSlack canal={canalSlack} ouvert={ecritureOuverte} />
  ) : null;

  // Sans intervenant, le canal reste accessible : son lien, et le chef de projet à y inviter.
  if (intervenants.length === 0) {
    return (
      <Flex direction="column" gap="medium">
        <EtatVide image="contacts" message={SANS_INTERVENANT} />
        {sectionSlack}
      </Flex>
    );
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
            <TableHeader width={LARGEUR_JEH}>JEH</TableHeader>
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
            const fiche = lienFicheContact(portalId, id);
            return (
              <TableRow key={id}>
                <TableCell width="min">
                  <Flex direction="row" align="center" gap="extra-small">
                    <Link href={{ url: fiche, external: true }}>{nom}</Link>
                    {/* Sa validité en pastille, le libellé en infobulle. HubSpot muet : rien
                        plutôt qu'une validité devinée. */}
                    {intervenant.validite !== null ? (
                      <Pastille
                        lien={fiche}
                        variante={varianteValidite(intervenant.validite)}
                        infobulle={`Validité : ${intervenant.validite_libelle ?? ''}`}
                      />
                    ) : null}
                  </Flex>
                </TableCell>
                <TableCell width={LARGEUR_JEH}>
                  {/* Pas de JEH connus : un zéro se lirait comme une répartition nulle. En ligne :
                      un paragraphe garde sa marge basse et remonte au-dessus des autres cellules. */}
                  <Text inline>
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
                    <MenuNouveauDocument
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

      {sectionSlack}
    </Flex>
  );
}
