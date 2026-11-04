import { useIntervenants } from "../../hooks/useEtudes";
import {
  depuis,
  formaterDate,
  formaterDateHeure,
  formaterEuros,
  formaterNombre,
  formaterPourcentage,
} from "../../lib/format";
import { libelleContact } from "../../lib/intervenants";
import type { EtudeJson, EtudeJsonPayload, IntervenantEtude } from "../../types/api";
import { Badge } from "../Badge";
import { Card, CardBody, CardHeader, Donnee } from "../Card";
import { CarteElements, CarteSynthese, TableauPhases } from "../ContenuEtude";

/** Onglet « Contenu de l'étude » : la lecture du JSON, chiffres clés et phases à gauche,
 *  synchronisation, transaction et personnes dans la colonne latérale. */
export function OngletContenu({ json }: { json: EtudeJson }) {
  const { payload } = json;
  // Les intervenants sont nommés depuis HubSpot à l'affichage (MET-18) : rien n'est stocké.
  const connus = useIntervenants();
  const nomContact = (id: string) => libelleContact(id, connus.data?.items);
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]">
      <div className="min-w-0 space-y-4">
        <ChiffresCles payload={payload} />
        <TableauPhases payload={payload} nomContact={nomContact} avecTotal />
        <CarteSynthese payload={payload} />
        <CarteElements payload={payload} />
      </div>
      <div className="min-w-0 space-y-4">
        <Fraicheur json={json} />
        <Transaction payload={payload} />
        <Personnes payload={payload} nomContact={nomContact} />
      </div>
    </div>
  );
}

/**
 * Montant de la transaction (HubSpot) à côté du prix total (calculé depuis les
 * phases) : ce sont deux chiffres distincts, et un devis sans phases afficherait
 * 0 € seul — lu comme le montant de l'étude alors que HubSpot en porte un autre.
 */
function ChiffresCles({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <dl className="grid gap-4 px-4 py-4 sm:grid-cols-3 [&_dd]:text-xl [&_dd]:font-semibold">
        <Donnee libelle="Montant de la transaction">
          {formaterEuros(payload.transaction?.montant)}
        </Donnee>
        <Donnee libelle="Prix total des phases">
          {formaterEuros(payload.totaux?.prix_total)}
        </Donnee>
        <Donnee libelle="Nombre total de JEH">
          {formaterNombre(payload.totaux?.nb_jeh_total)}
        </Donnee>
      </dl>
    </Card>
  );
}

/* -- Colonne latérale ----------------------------------------------------- */

/** MET-08, ADM-05 — fraîcheur du JSON d'étude. La resynchronisation elle-même
 *  se déclenche depuis l'en-tête de page. */
function Fraicheur({ json }: { json: EtudeJson }) {
  // Bloc `phasage` : posé par l'application d'une analyse confirmée (PHA-06), nul
  // tant qu'aucune ne l'a été. Rien n'est affiché dans ce cas : une étude sans
  // phasage n'est pas une étude en défaut, c'est une étude qui n'en est pas là.
  // L'analyse EN COURS, elle, ne vit pas dans le JSON : son état se suit dans
  // l'onglet « Phasage technique », qui l'interroge tant qu'elle travaille.
  const phasage = json.payload.phasage;
  const phasageApplique = Boolean(phasage?.applique_le ?? phasage?.analyse_id);

  return (
    <Card>
      <CardHeader titre="Synchronisation" />
      {/* MET-08 — le verdict « périmée » est calculé par le serveur (seuil
          configurable) plutôt que redeviné ici. */}
      <dl className="grid grid-cols-2 gap-4 px-4 py-4">
        <div className="col-span-2">
          <Donnee
            libelle="Dernière synchronisation"
            indice={json.fraicheur.sync_at ? depuis(json.fraicheur.sync_at) : undefined}
          >
            {json.fraicheur.sync_at
              ? formaterDateHeure(json.fraicheur.sync_at)
              : "Jamais synchronisée"}
          </Donnee>
        </div>
        <Donnee libelle="État">
          <Badge ton={json.fraicheur.perimee ? "warn" : "ok"}>
            {json.fraicheur.perimee ? "Périmée" : "À jour"}
          </Badge>
        </Donnee>
        {phasageApplique && (
          <Donnee libelle="Analyse appliquée" indice={phasage?.fichier ?? undefined}>
            {formaterDateHeure(phasage?.applique_le)}
          </Donnee>
        )}
      </dl>
    </Card>
  );
}

/**
 * Montants et dates recopiés de la transaction (§5.4.1). Frais de gestion et
 * éco-participation sont des MONTANTS, en euros (§15.8).
 */
function Transaction({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Transaction" />
      <dl className="grid grid-cols-2 gap-4 px-4 py-4">
        <div className="col-span-2">
          {/* Ce que les phases doivent totaliser : le montant, lui, y ajoute les frais. */}
          <Donnee libelle="Montant total sans frais">
            {formaterEuros(payload.transaction?.montant_total_sans_frais)}
          </Donnee>
        </div>
        <Donnee libelle="Frais de gestion facturés">
          {formaterEuros(payload.transaction?.montant_frais_gestion)}
        </Donnee>
        <Donnee libelle="Éco-participation facturée">
          {formaterEuros(payload.transaction?.montant_eco_participation)}
        </Donnee>
        <Donnee libelle="Date de signature">{formaterDate(payload.dates?.signature)}</Donnee>
        <Donnee libelle="Date de fin d'étude">{formaterDate(payload.dates?.fin_etude)}</Donnee>
      </dl>
    </Card>
  );
}

/** MET-11, MET-18 — chaque personne porte son identifiant de contact HubSpot, et
 *  l'intervenant son taux de rétribution. Les intervenants sont nommés à l'affichage
 *  (`nomContact`) ; les clients, que `/etudes/intervenants` ne couvre pas, restent
 *  désignés par leur identifiant. */
function Personnes({
  payload,
  nomContact,
}: {
  payload: EtudeJsonPayload;
  nomContact: (hubspotContactId: string) => string;
}) {
  const intervenants = payload.personnes?.intervenants ?? [];
  const clients = payload.personnes?.clients ?? [];

  // JEH par intervenant : CALCULÉS (MET-06), toutes phases confondues. Vides tant
  // qu'aucune analyse de phasage n'a été appliquée — la ligne se réduit alors à
  // l'identifiant, comme avant le phasage.
  const jehParIntervenant = new Map(
    (payload.totaux?.jeh_par_intervenant ?? []).map((entree) => [
      entree.hubspot_contact_id,
      entree.nb_jeh,
    ]),
  );

  return (
    <Card>
      <CardHeader titre="Personnes" />
      <CardBody className="space-y-4">
        <div>
          <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
            Intervenants
          </h3>
          {intervenants.length === 0 ? (
            <p className="text-sm text-muted">Aucun contact référencé.</p>
          ) : (
            <ul className="space-y-1.5">
              {intervenants.map((intervenant, index) => (
                <li key={intervenant.hubspot_contact_id || index} className="text-sm">
                  {nomContact(intervenant.hubspot_contact_id)}
                  <DetailIntervenant
                    intervenant={intervenant}
                    nbJeh={jehParIntervenant.get(intervenant.hubspot_contact_id)}
                  />
                </li>
              ))}
            </ul>
          )}
        </div>

        <div>
          <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
            Clients
          </h3>
          {clients.length === 0 ? (
            <p className="text-sm text-muted">Aucun contact référencé.</p>
          ) : (
            <ul className="space-y-1">
              {clients.map((client, index) => (
                <li key={client.hubspot_contact_id || index} className="font-mono text-sm">
                  {client.hubspot_contact_id}
                </li>
              ))}
            </ul>
          )}
        </div>
      </CardBody>
    </Card>
  );
}

/**
 * Rétribution et JEH d'un intervenant, quand ils existent.
 *
 * Le taux de rétribution RESTE un pourcentage — c'est la part du prix du JEH qui
 * revient à l'intervenant (§5.4.1), et le contrat l'exprime en fraction (0,55 pour
 * 55 %) : le convertir en euros n'aurait aucun sens. Tant que la rétribution n'est
 * pas fixée et qu'aucun phasage n'est appliqué, rien ne s'affiche.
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
  return <span className="ml-2 text-xs text-muted">{details.join(" · ")}</span>;
}
