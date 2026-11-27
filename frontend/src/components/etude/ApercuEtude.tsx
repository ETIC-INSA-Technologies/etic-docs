import { type ReactNode, useEffect, useRef, useState } from "react";
import {
  Button,
  ConfirmDialog,
  DetailItem,
  DetailList,
  Disclosure,
  SectionCard,
  StatGrid,
  StatTile,
  compte,
  formaterDate,
  formaterDateHeure,
  formaterMontant,
  formaterNombre,
  formaterPourcentage,
  useFreshDialog,
} from "@etic-insa/ui";
import { useContenuCorrigeable } from "../../hooks/useActionsEtude";
import { useNomClient, useNomContact } from "../../hooks/useEtudes";
import { type CibleCorrection, cibleReparation } from "../../lib/corrections";
import { arrondiAuCentieme } from "../../lib/parametres";
import type {
  ReparationContenu,
  EtudeJson,
  EtudeJsonPayload,
  IntervenantEtude,
} from "../../types/api";
import { ElementsEtude, Synthese, TableauPhases } from "../ContenuEtude";
import { CorrectionContenu } from "./CorrectionContenu";
import { useSaisieEnCours } from "./GardeFiche";
import { DialogueFrais } from "./DialogueFrais";
import { DialogueRetribution } from "./DialogueRetribution";

/** Le bouton d'une incohérence dans « À traiter » : la correction demandée ; un nouvel objet à
 *  chaque demande, émis une fois le contenu relu. */
export interface DemandeReparation {
  demandee: ReparationContenu;
}

/** Ce que la correction du contenu montre : la cible (absente : tout), et les numéros des
 *  phases que l'incohérence envoie reprendre, signalées dans l'éditeur. */
interface Vise {
  cible: CibleCorrection | undefined;
  phasesAReprendre: readonly number[];
  /** Ce que HubSpot porte, quand la réparation reprend HubSpot dans les phases. */
  objectifHubspot?: string | null;
}

/** La correction du contenu ouverte : les intervenants servis à l'ouverture, ce qu'elle
 *  montre, et sa clé de montage. */
interface OuvertureCorrection extends Vise {
  intervenants: readonly string[];
  cle: number;
}

/**
 * Onglet « Aperçu » : la lecture du JSON d'étude. Les chiffres clés une seule fois en tête ;
 * transaction et personnes côte à côte, chacune avec le geste qui la règle (frais, taux) ; les
 * phases sur toute la largeur (sept colonnes), avec « Corriger » (phases, livrables, éléments
 * client, sans analyse) ; synthèse et livrables repliés. La fraîcheur et sa synchronisation
 * sont dans l'en-tête de la fiche, pas ici.
 */
export function ApercuEtude({
  etudeId,
  json,
  reparation,
  onReparationTraitee,
  onReussite,
}: {
  etudeId: string;
  json: EtudeJson;
  /** Demande venue du bouton d'une incohérence de « À traiter » ; `null` : aucune. */
  reparation: DemandeReparation | null;
  /** La demande est servie, quelle qu'en soit l'issue : la fiche l'oublie. */
  onReparationTraitee: () => void;
  /** Annonce le retour d'un geste qui écrit (frais, taux). */
  onReussite: (message: string) => void;
}) {
  const { payload } = json;
  // Intervenants et clients sont nommés depuis HubSpot à l'affichage (MET-18) : rien n'est
  // stocké.
  const nomContact = useNomContact();
  const nomClient = useNomClient(
    etudeId,
    (payload.personnes?.clients ?? []).map((client) => client.hubspot_contact_id),
  );
  const nbLivrables = (payload.livrables?.length ?? 0) + (payload.elements_client?.length ?? 0);
  // Chaque ouverture remonte son dialogue : saisie et garde de saisie repartent de zéro.
  const frais = useFreshDialog();
  const taux = useFreshDialog();
  // GEN-17 hors génération : « Corriger » tant que l'étude a des phases. `null` : la correction
  // est fermée.
  const corrections = useContenuCorrigeable(etudeId).data?.corrections ?? null;
  const [ouverture, setOuverture] = useState<OuvertureCorrection | null>(null);
  const modifiee = useSaisieEnCours("correction");
  // Une demande de « À traiter » qui remplacerait une correction modifiée attend sa confirmation.
  const [remplacement, setRemplacement] = useState<Vise | null>(null);
  const [reparationServie, setReparationServie] = useState<DemandeReparation | null>(null);
  // Une nouvelle clé à chaque ouverture : l'éditeur repart de la cible et des listes servies.
  const ouvrir = ({ cible, phasesAReprendre, objectifHubspot }: Vise) => {
    if (corrections === null) return;
    setOuverture({
      intervenants: corrections.intervenants,
      cible,
      phasesAReprendre,
      objectifHubspot,
      cle: (ouverture?.cle ?? 0) + 1,
    });
  };
  const fermer = () => setOuverture(null);
  // Plus rien à corriger (phases retirées par le JSON, synchronisation) : la correction se
  // referme, et ne se rouvre pas d'elle-même. Ajusté au rendu, pas dans un effet.
  if (corrections === null && ouverture !== null) setOuverture(null);
  // Chaque demande de « À traiter » — un nouvel objet, émis sur le contenu relu — ouvre la
  // correction une fois. Elle ne remplace pas sans confirmation une correction modifiée : la
  // garde de la fiche ne retient que les départs de la fiche, pas ce changement-ci.
  if (reparation !== null && reparation !== reparationServie) {
    setReparationServie(reparation);
    const vise: Vise = {
      cible: cibleReparation(reparation.demandee.elements),
      phasesAReprendre: reparation.demandee.phases,
      objectifHubspot: reparation.demandee.cible,
    };
    if (ouverture !== null && modifiee) setRemplacement(vise);
    else ouvrir(vise);
  }
  // Servie — ouverte, à confirmer, ou sans phase à corriger —, la demande est traitée : la
  // fiche l'oublie, et un Aperçu remonté ne la ressert pas.
  useEffect(() => {
    if (reparationServie !== null) onReparationTraitee();
  }, [reparationServie, onReparationTraitee]);
  // Ouverte depuis « À traiter », plus haut dans la fiche : la correction vient à l'écran.
  // « Corriger », lui, est déjà sous les yeux.
  const zoneCorrection = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (ouverture?.cible !== undefined) {
      zoneCorrection.current?.scrollIntoView?.({ block: "start", behavior: "smooth" });
    }
  }, [ouverture]);

  return (
    <div className="flex flex-col gap-6">
      <ChiffresCles payload={payload} />
      <div className="grid gap-6 md:grid-cols-2">
        <Montants
          payload={payload}
          action={
            <Button variant="outline" size="sm" onClick={frais.ouvrir}>
              Fixer les frais
            </Button>
          }
        />
        <Personnes
          payload={payload}
          nomContact={nomContact}
          nomClient={nomClient}
          action={
            (payload.personnes?.intervenants?.length ?? 0) > 0 ? (
              <Button variant="outline" size="sm" onClick={taux.ouvrir}>
                Fixer les taux
              </Button>
            ) : null
          }
        />
      </div>
      {corrections && ouverture !== null ? (
        // À la place des phases et des livrables qu'elle corrige.
        <div ref={zoneCorrection} className="scroll-mt-4">
        <CorrectionContenu
          key={ouverture.cle}
          etudeId={etudeId}
          corrections={corrections}
          intervenantsOuverture={ouverture.intervenants}
          cible={ouverture.cible}
          phasesAReprendre={ouverture.phasesAReprendre}
          objectifHubspot={ouverture.objectifHubspot}
          onFermer={fermer}
          onEnregistree={(incoherences) => {
            fermer();
            onReussite(
              incoherences === 0
                ? "Correction enregistrée."
                : `Correction enregistrée. Elle crée ${compte(incoherences, "incohérence", "incohérences")}, à traiter ci-dessus.`,
            );
          }}
        />
        </div>
      ) : (
        <TableauPhases
          payload={payload}
          nomContact={nomContact}
          actions={
            corrections ? (
              <Button variant="outline" size="sm" onClick={() => ouvrir({ cible: undefined, phasesAReprendre: [] })}>
                Corriger
              </Button>
            ) : null
          }
        />
      )}
      <ConfirmDialog
        titre="Remplacer la correction en cours"
        description="Ses modifications, qui ne sont pas enregistrées, seront perdues."
        libelleConfirmer="Remplacer"
        ouvert={remplacement !== null}
        onOuvertChange={(ouvert) => {
          if (!ouvert) setRemplacement(null);
        }}
        onConfirmer={() => {
          if (remplacement) ouvrir(remplacement);
        }}
      />
      <Disclosure titre="Synthèse" variante="carte">
        <Synthese payload={payload} />
      </Disclosure>
      {ouverture === null && (
        <Disclosure
          titre="Livrables et éléments à fournir par le client"
          compteur={nbLivrables > 0 ? nbLivrables : undefined}
          variante="carte"
        >
          <ElementsEtude payload={payload} />
        </Disclosure>
      )}
      {frais.monte && (
        <DialogueFrais
          key={frais.cle}
          etudeId={etudeId}
          ouvert={frais.ouvert}
          onOuvertChange={frais.onOuvertChange}
          onReussite={onReussite}
        />
      )}
      {taux.monte && (
        <DialogueRetribution
          key={taux.cle}
          etudeId={etudeId}
          nomContact={nomContact}
          ouvert={taux.ouvert}
          onOuvertChange={taux.onOuvertChange}
          onReussite={onReussite}
        />
      )}
    </div>
  );
}

/**
 * Montant total de la transaction (HubSpot, `amount`, frais compris), et prix total des phases
 * (calculé, MET-06) quand il ne concorde pas. Les phases totalisent le montant total SANS frais,
 * c'est donc à lui que le prix se compare (au montant total tant qu'il n'est pas renseigné) :
 * égaux au centime, le prix n'est pas répété (R16), le montant sans frais étant déjà dans la
 * carte Transaction ; différents, ou l'un absent, il s'affiche — un devis sans phases
 * afficherait sinon un montant seul, lu comme celui des phases.
 * C'est une règle d'affichage, pas le contrôle du serveur, qui tolère un arrondi par JEH : seul
 * un écart au-delà de cette tolérance est signalé dans « À traiter ». Le nombre de phases et
 * leur détail sont dans le tableau des phases.
 */
function ChiffresCles({ payload }: { payload: EtudeJsonPayload }) {
  const montant = payload.transaction?.montant;
  const sansFrais = payload.transaction?.montant_total_sans_frais;
  const prixTotal = payload.totaux?.prix_total;
  // Sans montant sans frais renseigné, le montant total en tient lieu : une étude sans frais
  // n'affiche pas deux fois le même chiffre. Comparés au centime, comme ils s'affichent.
  const reference = typeof sansFrais === "number" ? sansFrais : montant;
  const concordent =
    typeof reference === "number" &&
    typeof prixTotal === "number" &&
    arrondiAuCentieme(reference) === arrondiAuCentieme(prixTotal);
  return (
    <StatGrid largeurMin="11rem">
      <StatTile libelle="Montant total" valeur={formaterMontant(montant)} />
      {!concordent && <StatTile libelle="Prix total des phases" valeur={formaterMontant(prixTotal)} />}
      <StatTile libelle="Nombre total de JEH" valeur={formaterNombre(payload.totaux?.nb_jeh_total)} />
    </StatGrid>
  );
}

/**
 * Montants et dates recopiés de la transaction (§5.4.1). Frais de gestion et
 * éco-participation sont des MONTANTS, en euros (§15.8). Le phasage appliqué ne figure que
 * s'il l'a été (PHA-06) : une étude sans phasage n'est pas en défaut.
 */
function Montants({ payload, action }: { payload: EtudeJsonPayload; action: ReactNode }) {
  const phasage = payload.phasage;
  const phasageApplique = Boolean(phasage?.applique_le ?? phasage?.analyse_id);
  return (
    <SectionCard titre="Transaction" actions={action}>
      <DetailList>
        {/* Ce que les phases doivent totaliser : le montant, lui, y ajoute les frais. */}
        <DetailItem libelle="Montant total sans frais">
          {formaterMontant(payload.transaction?.montant_total_sans_frais)}
        </DetailItem>
        <DetailItem libelle="Frais de gestion facturés">
          {formaterMontant(payload.transaction?.montant_frais_gestion)}
        </DetailItem>
        <DetailItem libelle="Éco-participation facturée">
          {formaterMontant(payload.transaction?.montant_eco_participation)}
        </DetailItem>
        <DetailItem libelle="Date de signature">{formaterDate(payload.dates?.signature)}</DetailItem>
        <DetailItem libelle="Date de fin d'étude">
          {formaterDate(payload.dates?.fin_etude)}
        </DetailItem>
        {phasageApplique && (
          <DetailItem libelle="Analyse appliquée">
            {formaterDateHeure(phasage?.applique_le)}
            {phasage?.fichier && (
              <span className="block text-xs text-muted-foreground">{phasage.fichier}</span>
            )}
          </DetailItem>
        )}
      </DetailList>
    </SectionCard>
  );
}

/** MET-11, MET-18 — chaque intervenant porte son taux de rétribution et ses JEH ; intervenants
 *  (`nomContact`) et clients (`nomClient`) sont nommés à l'affichage. */
function Personnes({
  payload,
  nomContact,
  nomClient,
  action,
}: {
  payload: EtudeJsonPayload;
  nomContact: (hubspotContactId: string) => string;
  nomClient: (hubspotContactId: string) => string;
  action: ReactNode;
}) {
  const intervenants = payload.personnes?.intervenants ?? [];
  const clients = payload.personnes?.clients ?? [];
  // JEH par intervenant : CALCULÉS (MET-06), toutes phases confondues. Vides tant qu'aucune
  // analyse de phasage n'a été appliquée.
  const jehParIntervenant = new Map(
    (payload.totaux?.jeh_par_intervenant ?? []).map((entree) => [
      entree.hubspot_contact_id,
      entree.nb_jeh,
    ]),
  );

  return (
    <SectionCard titre="Personnes" actions={action}>
      <DetailList>
        <DetailItem libelle="Intervenants">
          {intervenants.length === 0 ? (
            <span className="text-muted-foreground">Aucun contact référencé.</span>
          ) : (
            <ul className="flex flex-col gap-1">
              {intervenants.map((intervenant, index) => (
                <li key={intervenant.hubspot_contact_id || index}>
                  {nomContact(intervenant.hubspot_contact_id)}
                  <DetailIntervenant
                    intervenant={intervenant}
                    nbJeh={jehParIntervenant.get(intervenant.hubspot_contact_id)}
                  />
                </li>
              ))}
            </ul>
          )}
        </DetailItem>
        <DetailItem libelle="Clients">
          {clients.length === 0 ? (
            <span className="text-muted-foreground">Aucun contact référencé.</span>
          ) : (
            <ul className="flex flex-col gap-1">
              {clients.map((client, index) => (
                <li key={client.hubspot_contact_id || index}>
                  {nomClient(client.hubspot_contact_id)}
                </li>
              ))}
            </ul>
          )}
        </DetailItem>
      </DetailList>
    </SectionCard>
  );
}

/**
 * Rétribution et JEH d'un intervenant, quand ils existent. Le taux de rétribution RESTE un
 * pourcentage — la part du prix du JEH qui revient à l'intervenant (§5.4.1), exprimée en
 * fraction par le contrat (0,55 pour 55 %).
 */
function DetailIntervenant({
  intervenant,
  nbJeh,
}: {
  intervenant: IntervenantEtude;
  nbJeh: number | undefined;
}) {
  const details = [
    typeof intervenant.taux_retribution === "number"
      ? `${formaterPourcentage(intervenant.taux_retribution, { decimales: 2 })} de rétribution`
      : null,
    typeof nbJeh === "number" ? `${formaterNombre(nbJeh)} JEH` : null,
  ].filter((detail): detail is string => detail !== null);

  if (details.length === 0) return null;
  return <span className="block text-xs text-muted-foreground">{details.join(" · ")}</span>;
}
