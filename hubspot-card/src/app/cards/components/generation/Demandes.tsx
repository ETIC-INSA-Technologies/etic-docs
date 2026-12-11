/**
 * Ce que la fenêtre de génération demande (§5.7), **tel que le serveur le décide** : l'aperçu sert
 * une liste ordonnée de demandes, et la carte rend chacune selon sa `sorte`, un sous-composant par
 * sorte. Elle ne compare ni code, ni famille, ni cible : une sorte qu'elle ne connaît pas encore
 * n'est pas rendue, et la génération reste celle que le serveur accepte.
 *
 * - `intervenant` (MET-16) : rien à rendre quand la ligne d'où part la fenêtre l'a déjà désigné
 *   (HUB-09) ou quand le document d'origine le fixe (un RMAV reprend celui de son RM) ; sinon une
 *   liste des intervenants de l'étude ;
 * - `livrable` (MET-20, le PVFR) : rien à rendre quand la ligne de livrable d'où
 *   part la fenêtre l'a déjà désigné ; sinon la liste des livrables de l'étude ;
 * - `signataire` : plusieurs contacts portent le libellé « Signataire », la liste fait choisir
 *   celui qui signe, sans présélection ;
 * - `type_client` (GEN-14) : particulier ou entreprise, enregistré dès qu'il change, avant la
 *   génération — l'aperçu recalculé remplace le précédent ;
 * - `recettes` (GEN-13, template à échéancier) : l'interrupteur des lignes de recette, enregistré
 *   dès qu'il bascule, avant la génération — l'aperçu recalculé remplace le précédent ;
 * - `synthese_cc` (GEN-20, étude CC) : description et objectifs, un champ par objectif, enregistrés
 *   à part avant la génération ;
 * - `acompte` (GEN-18, CE et BC) : l'interrupteur et le pourcentage, enregistrés à part avant la
 *   génération — l'aperçu recalculé par le serveur remplace alors le précédent ;
 * - `phases`, `livrables` et `elements_client` (GEN-17) : un seul éditeur pour les trois
 *   (`Correction.tsx`), enregistré de même avant la génération ;
 * - `sans_photo` (GEN-19) : les photos ETIC Members absentes, puis la case qui assume de générer
 *   avec l'image du template à leur place ;
 * - `confirmation` (GEN-06) : la suggestion d'avenant **d'abord**, puis la case qui assume la
 *   régénération d'un document envoyé ou signé.
 *
 * Répondre à une désignation relance la simulation (`useGeneration`) : l'aperçu affiché porte
 * toujours sur la cible choisie.
 */

import {
  Alert,
  Button,
  Checkbox,
  Flex,
  LoadingButton,
  Select,
  StatusTag,
  StepperInput,
  Text,
  TextArea,
  Toggle,
} from '@hubspot/ui-extensions';
import { useState } from 'react';

import type {
  DemandeAcompte as Acompte,
  DemandeConfirmation as Confirmation,
  DemandeElementsClient,
  DemandeGeneration,
  DemandeIntervenant as Intervenant,
  DemandeLivrable as Livrable,
  DemandeLivrables,
  DemandePhases,
  DemandeSansPhoto as SansPhoto,
  DemandeSignataire as Signataire,
  DemandeSyntheseCc as SyntheseCc,
  DemandeTypeClient as TypeClientDemande,
  MontantsAcompte,
  Regeneration,
  TypeAvenant,
  TypeClient,
} from '../../api/types.ts';
import type { SyntheseCcSaisie } from '../../api/client.ts';
import type { EtatGeneration } from '../../hooks/useGeneration.ts';
import { useSaisieSignalee } from '../../hooks/useSaisies.ts';
import { libelleOptionDemande } from '../../livrables.ts';
import { Correction } from './Correction.tsx';
import {
  formaterMontant,
  formaterPourcentage,
  nomIntervenant,
} from '../../format.ts';
import { OPTIONS_TYPE_CLIENT } from '../BlocsContenu.tsx';
import { LienDocument, StatutDocument } from '../CellulesDocument.tsx';
import {
  BoutonAjouterObjectif,
  ChampsObjectifs,
  useObjectifsCc,
} from '../ObjectifsCc.tsx';

interface ProprietesDemandes {
  generation: EtatGeneration;
  /** Noms des intervenants lus dans HubSpot, pour nommer les options (MET-18). */
  nomsIntervenants: ReadonlyMap<string, string>;
  /** Vrai pendant une écriture : aucune réponse ne doit partir en double. */
  occupe: boolean;
}

export function Demandes({
  generation,
  nomsIntervenants,
  occupe,
}: ProprietesDemandes) {
  const apercu = generation.apercu;
  if (apercu === null || apercu.demandes.length === 0) {
    return null;
  }
  // GEN-17 : phases, livrables et éléments client se corrigent dans un seul éditeur, à la place
  // de la première de ces demandes.
  let phases: DemandePhases | null = null;
  let livrables: DemandeLivrables | null = null;
  let elementsClient: DemandeElementsClient | null = null;
  for (const demande of apercu.demandes) {
    if (demande.sorte === 'phases') {
      phases = demande;
    } else if (demande.sorte === 'livrables') {
      livrables = demande;
    } else if (demande.sorte === 'elements_client') {
      elementsClient = demande;
    }
  }
  const premiereCorrection = phases ?? livrables ?? elementsClient;
  return (
    <Flex direction="column" gap="small">
      {apercu.demandes.map((demande) =>
        demande.sorte === 'phases' ||
        demande.sorte === 'livrables' ||
        demande.sorte === 'elements_client' ? (
          demande === premiereCorrection ? (
            <Correction
              key="correction"
              phases={phases}
              livrables={livrables}
              elementsClient={elementsClient}
              generation={generation}
              nomsIntervenants={nomsIntervenants}
              occupe={occupe}
            />
          ) : null
        ) : (
          <UneDemande
            key={demande.sorte}
            demande={demande}
            regeneration={apercu.regeneration}
            generation={generation}
            nomsIntervenants={nomsIntervenants}
            occupe={occupe}
          />
        ),
      )}
    </Flex>
  );
}

function UneDemande({
  demande,
  regeneration,
  generation,
  nomsIntervenants,
  occupe,
}: {
  demande: DemandeGeneration;
  regeneration: Regeneration | null;
  generation: EtatGeneration;
  nomsIntervenants: ReadonlyMap<string, string>;
  occupe: boolean;
}) {
  switch (demande.sorte) {
    case 'intervenant':
      return generation.designationFixee('intervenant') ? null : (
        <DemandeIntervenant
          demande={demande}
          nomsIntervenants={nomsIntervenants}
          onChoisir={generation.choisirIntervenant}
          occupe={occupe}
        />
      );
    case 'livrable':
      return generation.designationFixee('livrable') ? null : (
        <DemandeLivrable
          demande={demande}
          onChoisir={generation.choisirLivrable}
          occupe={occupe}
        />
      );
    case 'signataire':
      return (
        <DemandeSignataire
          demande={demande}
          onChoisir={generation.choisirSignataire}
          occupe={occupe}
        />
      );
    case 'type_client':
      return (
        <DemandeTypeClient
          demande={demande}
          onChoisir={generation.enregistrerTypeClient}
          occupe={occupe}
        />
      );
    case 'recettes':
      return (
        <Toggle
          label="Recettes dans l'échéancier"
          name="recettes-echeancier"
          checked={demande.recettes}
          readOnly={occupe}
          onChange={(recettes) => {
            if (recettes !== demande.recettes) {
              generation.enregistrerRecettes(recettes);
            }
          }}
        />
      );
    case 'synthese_cc':
      return (
        <DemandeSyntheseCc
          // Un nouvel aperçu (après « Enregistrer ») repart de ce que le serveur a retenu.
          key={`${demande.description}-${demande.objectifs.join('\n')}`}
          demande={demande}
          onEnregistrer={generation.enregistrerSyntheseCc}
          enregistrement={generation.actionEnCours === 'synthese_cc'}
          occupe={occupe}
        />
      );
    case 'acompte':
      return (
        <DemandeAcompte
          // Un nouvel aperçu (après « Enregistrer ») repart de ce que le serveur a retenu.
          key={`${demande.actif}-${demande.pourcentage}-${demande.enregistre}`}
          demande={demande}
          onEnregistrer={generation.enregistrerAcompte}
          enregistrement={generation.actionEnCours === 'acompte'}
          occupe={occupe}
        />
      );
    case 'sans_photo':
      return (
        <DemandeSansPhoto
          demande={demande}
          accepte={generation.sansPhotoAccepte}
          onAccepter={generation.accepterSansPhoto}
          occupe={occupe}
        />
      );
    case 'confirmation':
      return regeneration === null ? null : (
        <DemandeConfirmation
          demande={demande}
          regeneration={regeneration}
          accepte={generation.outrepasserConfirmation}
          onChoisirAvenant={(avenant) => {
            // L'avenant suggéré complète le document conservé : il en est l'origine.
            generation.choisirType(avenant.id, demande.document_id);
          }}
          onAccepter={generation.accepterRegeneration}
          occupe={occupe}
        />
      );
    default:
      return null;
  }
}

/** MET-16 — l'intervenant du document, parmi ceux de l'étude. */
function DemandeIntervenant({
  demande,
  nomsIntervenants,
  onChoisir,
  occupe,
}: {
  demande: Intervenant;
  nomsIntervenants: ReadonlyMap<string, string>;
  onChoisir: (hubspotContactId: string) => void;
  occupe: boolean;
}) {
  // Fixé par le document d'origine : il n'y a rien à choisir.
  if (!demande.modifiable) {
    return null;
  }
  return (
    <Select
      label="Intervenant"
      name="intervenant"
      placeholder="Choisir un intervenant"
      required
      value={demande.hubspot_contact_id ?? undefined}
      readOnly={occupe}
      options={demande.options.map((id) => ({
        label: nomIntervenant(nomsIntervenants.get(id), id),
        value: id,
      }))}
      onChange={(valeur) => {
        onChoisir(String(valeur));
      }}
    />
  );
}

/** MET-20 — le livrable du document, parmi ceux de l'étude. */
function DemandeLivrable({
  demande,
  onChoisir,
  occupe,
}: {
  demande: Livrable;
  onChoisir: (livrableId: string) => void;
  occupe: boolean;
}) {
  return (
    <Select
      label="Livrable"
      name="livrable"
      placeholder="Choisir un livrable"
      required
      value={demande.livrable_id ?? undefined}
      readOnly={occupe}
      options={demande.options.map((option) => ({
        label: libelleOptionDemande(option),
        value: option.id,
      }))}
      onChange={(valeur) => {
        onChoisir(String(valeur));
      }}
    />
  );
}

/**
 * Plusieurs contacts portent le libellé « Signataire » : lequel signe ce document. Aucun n'est
 * présélectionné ; le choix relance la simulation, et le document le garde pour l'envoi.
 */
function DemandeSignataire({
  demande,
  onChoisir,
  occupe,
}: {
  demande: Signataire;
  onChoisir: (hubspotContactId: string) => void;
  occupe: boolean;
}) {
  return (
    <Select
      label="Signataire"
      name="signataire"
      placeholder="Choisir le signataire"
      required
      value={demande.signataire_contact_id ?? undefined}
      readOnly={occupe}
      options={demande.options.map((option) => ({
        label: libelleSignataire(option),
        value: option.hubspot_contact_id,
      }))}
      onChange={(valeur) => {
        onChoisir(String(valeur));
      }}
    />
  );
}

function libelleSignataire(option: Signataire['options'][number]): string {
  const nom = nomIntervenant(option.nom_complet, option.hubspot_contact_id);
  return option.email === null || option.email === undefined
    ? nom
    : `${nom} (${option.email})`;
}

/**
 * GEN-14 — le client est-il un particulier ou une entreprise ? Pré-rempli par le serveur ; choisir
 * l'autre l'enregistre aussitôt, et l'aperçu recalculé remplace le précédent. Partagé avec
 * l'onglet Trésorerie, où l'état relu remplace le précédent.
 */
export function DemandeTypeClient({
  demande,
  onChoisir,
  occupe,
}: {
  demande: TypeClientDemande;
  onChoisir: (typeClient: TypeClient) => void;
  occupe: boolean;
}) {
  return (
    <Select
      label="Client"
      name="type-client"
      required
      value={demande.type_client}
      readOnly={occupe}
      options={[...OPTIONS_TYPE_CLIENT]}
      onChange={(valeur) => {
        const choisi = OPTIONS_TYPE_CLIENT.find(
          (option) => option.value === valeur,
        );
        if (choisi !== undefined && choisi.value !== demande.type_client) {
          onChoisir(choisi.value);
        }
      }}
    />
  );
}

/**
 * GEN-20 — la description et les objectifs d'une convention cadre, qui n'a pas de phasage. Un champ
 * par objectif, chacun une puce du document : « Ajouter un objectif » et « Retirer » en règlent le
 * nombre. « Enregistrer » l'écrit et remplace l'aperçu par celui que le serveur recalcule.
 */
function DemandeSyntheseCc({
  demande,
  onEnregistrer,
  enregistrement,
  occupe,
}: {
  demande: SyntheseCc;
  onEnregistrer: (synthese: SyntheseCcSaisie) => void;
  enregistrement: boolean;
  occupe: boolean;
}) {
  const [description, setDescription] = useState(demande.description ?? '');
  // Au moins un objectif : le document en fait une liste à puces.
  const objectifs = useObjectifsCc(demande.objectifs, 1);
  const textes = objectifs.textes;
  const modifie =
    description.trim() !== (demande.description ?? '') ||
    textes.join('\n') !== demande.objectifs.join('\n');
  const valide = description.trim() !== '' && objectifs.valides;
  const aJour = demande.enregistre && !modifie;
  useSaisieSignalee('synthese_cc', modifie);
  return (
    <Flex direction="column" gap="extra-small">
      <Text format={{ fontWeight: 'demibold' }}>
        Synthèse de la convention cadre
      </Text>
      {demande.consignes.map((consigne) => (
        <Text key={consigne} variant="microcopy">
          {consigne}
        </Text>
      ))}
      <TextArea
        label="Description"
        name="synthese-cc-description"
        required
        value={description}
        rows={3}
        readOnly={occupe}
        error={description.trim() === ''}
        onInput={setDescription}
      />
      <ChampsObjectifs saisie={objectifs} nom="synthese-cc" occupe={occupe} />
      <Flex direction="row" gap="small" align="center">
        <BoutonAjouterObjectif saisie={objectifs} occupe={occupe} />
        <LoadingButton
          size="sm"
          variant={aJour ? 'secondary' : 'primary'}
          loading={enregistrement}
          disabled={occupe || !valide || aJour}
          onClick={() => {
            onEnregistrer({
              description: description.trim(),
              objectifs: textes,
            });
          }}
        >
          Enregistrer
        </LoadingButton>
        {aJour ? (
          <StatusTag variant="success" hollow>
            Enregistré
          </StatusTag>
        ) : null}
      </Flex>
    </Flex>
  );
}

/** Plage d'un acompte, celle du serveur, actif ou non : de 1 % à 99 % inclus, au centième. */
const ACOMPTE_MINIMUM = 1;
const ACOMPTE_MAXIMUM = 99;
const ACOMPTE_PAS = 0.01;

/** Vrai pour un pourcentage d'acompte accepté par le serveur. */
function acompteValide(valeur: number): boolean {
  const centiemes = valeur / ACOMPTE_PAS;
  return (
    valeur >= ACOMPTE_MINIMUM &&
    valeur <= ACOMPTE_MAXIMUM &&
    Math.abs(centiemes - Math.round(centiemes)) < 1e-6
  );
}

/**
 * GEN-18 — l'acompte d'une PC, CE ou BC : activé ou non, et son pourcentage visé, de 1 % à 99 %, au
 * centième, réglé par pas de 1 (le SDK n'a pas de curseur : un `StepperInput`). « Enregistrer » l'écrit et remplace l'aperçu par celui
 * que le serveur recalcule ; les montants affichés sont toujours ceux du serveur, jamais recalculés
 * ici. Partagé avec l'onglet Trésorerie.
 */
export function DemandeAcompte({
  demande,
  onEnregistrer,
  enregistrement,
  occupe,
}: {
  demande: Acompte;
  onEnregistrer: (actif: boolean, pourcentage: number) => void;
  enregistrement: boolean;
  occupe: boolean;
}) {
  const [actif, setActif] = useState(demande.actif);
  const [pourcentage, setPourcentage] = useState(demande.pourcentage);
  // Décoché, le champ est masqué mais le serveur garde le pourcentage pour le reproposer : une
  // saisie invalide n'écrase pas celui qu'il a enregistré.
  const saisieValide = acompteValide(pourcentage);
  const valeur = saisieValide || actif ? pourcentage : demande.pourcentage;
  const modifie = actif !== demande.actif || valeur !== demande.pourcentage;
  // Le serveur refuse un acompte actif hors de sa plage : « Enregistrer » ne l'envoie pas.
  const valide = !actif || saisieValide;
  const montants = demande.montants;
  useSaisieSignalee('acompte', modifie);
  return (
    <Flex direction="column" gap="extra-small">
      <Toggle
        label="Acompte"
        name="acompte-actif"
        checked={actif}
        readOnly={occupe}
        onChange={setActif}
      />
      {actif ? (
        <StepperInput
          label="Pourcentage visé du montant total HT (%)"
          name="acompte-pourcentage"
          value={pourcentage}
          min={ACOMPTE_MINIMUM}
          max={ACOMPTE_MAXIMUM}
          precision={2}
          stepSize={1}
          error={!saisieValide}
          validationMessage={
            saisieValide ? undefined : 'De 1 % à 99 %, au centième.'
          }
          readOnly={occupe}
          onChange={(valeur) => {
            setPourcentage(valeur);
          }}
        />
      ) : null}
      {modifie ? null : montants !== null ? (
        <Text variant="microcopy">
          {resumeMontants(demande.actif, montants)}
        </Text>
      ) : demande.sans_montants ? (
        <Text variant="microcopy">{demande.sans_montants}</Text>
      ) : null}
      <Flex direction="row" gap="small" align="center">
        <LoadingButton
          size="sm"
          variant={demande.enregistre && !modifie ? 'secondary' : 'primary'}
          loading={enregistrement}
          disabled={occupe || !valide || (demande.enregistre && !modifie)}
          onClick={() => {
            onEnregistrer(actif, valeur);
          }}
        >
          Enregistrer
        </LoadingButton>
        {demande.enregistre && !modifie ? (
          <StatusTag variant="success" hollow>
            Enregistré
          </StatusTag>
        ) : null}
      </Flex>
    </Flex>
  );
}

/**
 * « Acompte : 4 200 € HT (5 040 € TTC), soit 32,31 % : 1 000 € de frais + 8 JEH à 400 € ·
 * Solde : 8 800 € HT (10 560 € TTC) sur 13 000 € HT ». L'acompte facture les frais, puis un
 * nombre entier de JEH : son pourcentage réel atteint ou dépasse de peu celui visé.
 */
function resumeMontants(actif: boolean, montants: MontantsAcompte): string {
  const solde = `Solde : ${formaterMontant(montants.solde_ht)} HT (${formaterMontant(montants.solde_ttc)} TTC) sur ${formaterMontant(montants.total_ht)} HT`;
  if (!actif) return solde;
  const composition = [
    ...(montants.frais_ht > 0
      ? [`${formaterMontant(montants.frais_ht)} de frais`]
      : []),
    ...montants.jeh.map(
      (lot) => `${lot.nb_jeh} JEH à ${formaterMontant(lot.prix_jeh)}`,
    ),
  ].join(' + ');
  return `Acompte : ${formaterMontant(montants.acompte_ht)} HT (${formaterMontant(montants.acompte_ttc)} TTC), soit ${formaterPourcentage(montants.pourcentage_reel)} : ${composition} · ${solde}`;
}

/**
 * GEN-19 — un contact ETIC du document n'a pas de photo dans ETIC Members : le document peut être
 * généré, mais seulement après un accord explicite, l'image du template restant à sa place. Les
 * messages sont rédigés par le serveur, un par photo.
 */
function DemandeSansPhoto({
  demande,
  accepte,
  onAccepter,
  occupe,
}: {
  demande: SansPhoto;
  accepte: boolean;
  onAccepter: (accepte: boolean) => void;
  occupe: boolean;
}) {
  return (
    <Alert
      title={
        demande.photos.length > 1 ? 'Photos manquantes' : 'Photo manquante'
      }
      variant="warning"
    >
      <Flex direction="column" gap="extra-small">
        {demande.photos.map((photo) => (
          <Text key={photo.cle}>{photo.message}</Text>
        ))}
        <Checkbox
          name="generation-sans-photo"
          checked={accepte}
          onChange={onAccepter}
          readOnly={occupe}
        >
          Générer quand même : l&apos;image du modèle reste à la place de la
          photo.
        </Checkbox>
      </Flex>
    </Alert>
  );
}

/**
 * GEN-06 — la régénération d'un document envoyé ou signé : il est **conservé**, et un second
 * document ne sera créé qu'après un accord explicite.
 *
 * **L'ordre compte** : la suggestion d'avenant vient d'abord, la porte de sortie ensuite. Le
 * cahier veut que la confirmation *suggère* l'avenant (CEAV pour une CE, BCAV pour un BC, RMAV pour un RM) ;
 * c'est un conseil, pas un obstacle — d'où le bouton qui bascule la fenêtre sur un avenant **du
 * document conservé** (§15.14), puis, en dessous, la case qui assume la régénération.
 *
 * Le message est rédigé par le serveur (`regeneration.message`) : la carte n'en écrit pas un
 * second.
 */
function DemandeConfirmation({
  demande,
  regeneration,
  accepte,
  onChoisirAvenant,
  onAccepter,
  occupe,
}: {
  demande: Confirmation;
  regeneration: Regeneration;
  accepte: boolean;
  onChoisirAvenant: (avenant: TypeAvenant) => void;
  onAccepter: (accepte: boolean) => void;
  occupe: boolean;
}) {
  const avenant = demande.avenant;
  return (
    <Alert
      title="Un document de ce type a déjà été envoyé ou signé"
      variant="warning"
    >
      <Flex direction="column" gap="extra-small">
        <Text>{regeneration.message}</Text>
        <DocumentExistant regeneration={regeneration} />
        {avenant ? (
          <Flex direction="column" gap="flush">
            <Flex direction="row">
              <Button
                variant="primary"
                size="sm"
                disabled={occupe}
                onClick={() => onChoisirAvenant(avenant)}
              >
                {`Générer plutôt un ${avenant.libelle.toLocaleLowerCase('fr-FR')} (${avenant.code_affiche})`}
              </Button>
            </Flex>
          </Flex>
        ) : null}
        <Checkbox
          name="confirmation-regeneration"
          checked={accepte}
          onChange={onAccepter}
          readOnly={occupe}
        >
          Régénérer quand même : le document existant est conservé, un nouveau
          document est créé.
        </Checkbox>
      </Flex>
    </Alert>
  );
}

/** Le document déjà présent, avec son lien Drive et son statut. */
export function DocumentExistant({
  regeneration,
}: {
  regeneration: Regeneration;
}) {
  const existant = regeneration.document;
  return (
    <Flex direction="row" gap="small" align="center" wrap="wrap">
      <LienDocument document={existant} texte={existant.nom_fichier} />
      <StatutDocument document={existant} />
    </Flex>
  );
}
