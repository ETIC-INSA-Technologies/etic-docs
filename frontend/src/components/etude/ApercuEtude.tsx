import { type ReactNode, useState } from "react";
import {
  Button,
  DetailItem,
  DetailList,
  Disclosure,
  SectionCard,
  StatGrid,
  StatTile,
  compte,
  formaterDate,
  formaterDateHeure,
} from "@etic-insa/ui";
import { useContenuCorrigeable } from "../../hooks/useActionsEtude";
import { useDialogueNeuf } from "../../hooks/useDialogueNeuf";
import { useNomContact } from "../../hooks/useEtudes";
import { formaterEuros, formaterNombre, formaterPourcentage } from "../../lib/format";
import { libelleContactInconnu } from "../../lib/intervenants";
import type { EtudeJson, EtudeJsonPayload, IntervenantEtude } from "../../types/api";
import { ElementsEtude, Synthese, TableauPhases } from "../ContenuEtude";
import { CorrectionContenu } from "./CorrectionContenu";
import { DialogueFrais } from "./DialogueFrais";
import { DialogueRetribution } from "./DialogueRetribution";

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
  onReussite,
}: {
  etudeId: string;
  json: EtudeJson;
  /** Annonce le retour d'un geste qui écrit (frais, taux). */
  onReussite: (message: string) => void;
}) {
  const { payload } = json;
  // Les intervenants sont nommés depuis HubSpot à l'affichage (MET-18) : rien n'est stocké.
  const nomContact = useNomContact();
  const nbLivrables = (payload.livrables?.length ?? 0) + (payload.elements_client?.length ?? 0);
  // Chaque ouverture remonte son dialogue : saisie et garde de saisie repartent de zéro.
  const frais = useDialogueNeuf();
  const taux = useDialogueNeuf();
  // GEN-17 hors génération : « Corriger » tant que l'étude a des phases. Les intervenants
  // servis à l'ouverture ; `null` : la correction est fermée.
  const corrections = useContenuCorrigeable(etudeId).data?.corrections ?? null;
  const [intervenantsOuverture, setIntervenantsOuverture] = useState<readonly string[] | null>(
    null,
  );
  // Plus rien à corriger (phases retirées par le JSON, synchronisation) : la correction se
  // referme, et ne se rouvre pas d'elle-même. Ajusté au rendu, pas dans un effet.
  if (corrections === null && intervenantsOuverture !== null) setIntervenantsOuverture(null);

  return (
    <div className="flex flex-col gap-6">
      <ChiffresCles payload={payload} />
      <div className="grid items-start gap-6 md:grid-cols-2">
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
          action={
            (payload.personnes?.intervenants?.length ?? 0) > 0 ? (
              <Button variant="outline" size="sm" onClick={taux.ouvrir}>
                Fixer les taux
              </Button>
            ) : null
          }
        />
      </div>
      {corrections && intervenantsOuverture !== null ? (
        // À la place des phases et des livrables qu'elle corrige.
        <CorrectionContenu
          etudeId={etudeId}
          corrections={corrections}
          intervenantsOuverture={intervenantsOuverture}
          onFermer={() => setIntervenantsOuverture(null)}
          onEnregistree={(incoherences) => {
            setIntervenantsOuverture(null);
            onReussite(
              incoherences === 0
                ? "Correction enregistrée."
                : `Correction enregistrée. Elle crée ${compte(incoherences, "incohérence", "incohérences")}, à traiter ci-dessus.`,
            );
          }}
        />
      ) : (
        <TableauPhases
          payload={payload}
          nomContact={nomContact}
          actions={
            corrections ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIntervenantsOuverture(corrections.intervenants)}
              >
                Corriger
              </Button>
            ) : null
          }
        />
      )}
      <Disclosure titre="Synthèse" variante="carte">
        <Synthese payload={payload} />
      </Disclosure>
      {intervenantsOuverture === null && (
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
 * Montant de la transaction (HubSpot) et prix total (calculé depuis les phases) : deux chiffres
 * distincts (MET-06). Égaux, un seul s'affiche, avec leur concordance (R16) ; différents, les
 * deux côte à côte — un devis sans phases afficherait sinon 0 € seul, lu comme le montant de
 * l'étude. L'écart lui-même est signalé dans « À traiter ». Le nombre de phases et leur détail
 * sont dans le tableau des phases.
 */
function ChiffresCles({ payload }: { payload: EtudeJsonPayload }) {
  const montant = payload.transaction?.montant;
  const prixTotal = payload.totaux?.prix_total;
  // Comparés au centime, comme ils s'affichent.
  const concordent =
    typeof montant === "number" &&
    typeof prixTotal === "number" &&
    Math.round(montant * 100) === Math.round(prixTotal * 100);
  return (
    <StatGrid largeurMin="11rem">
      <StatTile
        libelle="Montant de la transaction"
        valeur={formaterEuros(montant)}
        indication={concordent ? "Concorde avec le prix total des phases" : undefined}
      />
      {!concordent && <StatTile libelle="Prix total des phases" valeur={formaterEuros(prixTotal)} />}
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
          {formaterEuros(payload.transaction?.montant_total_sans_frais)}
        </DetailItem>
        <DetailItem libelle="Frais de gestion facturés">
          {formaterEuros(payload.transaction?.montant_frais_gestion)}
        </DetailItem>
        <DetailItem libelle="Éco-participation facturée">
          {formaterEuros(payload.transaction?.montant_eco_participation)}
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

/** MET-11, MET-18 — chaque intervenant porte son taux de rétribution et ses JEH ; les
 *  intervenants sont nommés à l'affichage (`nomContact`). Les clients, que
 *  `/etudes/intervenants` ne couvre pas, restent désignés par leur contact HubSpot. */
function Personnes({
  payload,
  nomContact,
  action,
}: {
  payload: EtudeJsonPayload;
  nomContact: (hubspotContactId: string) => string;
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
                  {libelleContactInconnu(client.hubspot_contact_id)}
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
      ? `${formaterPourcentage(intervenant.taux_retribution)} de rétribution`
      : null,
    typeof nbJeh === "number" ? `${formaterNombre(nbJeh)} JEH` : null,
  ].filter((detail): detail is string => detail !== null);

  if (details.length === 0) return null;
  return <span className="block text-xs text-muted-foreground">{details.join(" · ")}</span>;
}
