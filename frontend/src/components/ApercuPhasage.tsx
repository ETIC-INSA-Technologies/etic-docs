import { useIntervenants } from "../hooks/useEtudes";
import { formaterEuros, formaterNombre } from "../lib/format";
import { libelleContact } from "../lib/intervenants";
import type { ApercuPhasage as Apercu, EtudeJsonPayload } from "../types/api";
import { Card, CardBody, CardHeader, Donnee } from "./Card";
import { CarteElements, CarteSynthese, TableauPhases } from "./ContenuEtude";
import { Table, Td, Th, Tr } from "./Table";

/**
 * PHA-06 — l'aperçu d'une analyse prête : ce que la confirmation ÉCRIRA.
 *
 * `apercu.json_etude` n'est pas un résumé du résultat, c'est le payload complet
 * tel qu'il serait persisté, champs calculés compris. L'écran le montre donc
 * vraiment — synthèse, phases avec leurs intervenants et leurs JEH, livrables,
 * éléments à fournir par le client, totaux — avec les mêmes blocs que l'onglet
 * « Contenu de l'étude », qu'il remplacera.
 *
 * Une seule chose y est montrée qui n'ira PAS dans le JSON : le nom que le
 * document donne à chaque intervenant rapproché. Le JSON ne porte que des
 * identifiants de contacts (MET-18, NFR-05) — sans ces noms, personne ne peut
 * vérifier que le rapprochement de PHA-04 a désigné les bonnes personnes.
 */
export function ApercuPhasage({ apercu }: { apercu: Apercu }) {
  const payload = apercu.json_etude;
  const connus = useIntervenants();
  const noms = new Map(
    (apercu.intervenants ?? []).map((intervenant) => [
      intervenant.hubspot_contact_id,
      intervenant.nom_document,
    ]),
  );
  const nomContact = (id: string) => noms.get(id) ?? libelleContact(id, connus.data?.items);

  return (
    <div className="space-y-4">
      <Rapprochement apercu={apercu} />
      <CarteSynthese payload={payload} />
      <TableauPhases payload={payload} nomContact={nomContact} signalerSansIntervenant />
      <Totaux payload={payload} nomContact={nomContact} />
      <CarteElements payload={payload} />
    </div>
  );
}

/** Le rapprochement lui-même (PHA-04) : le nom lu dans le document, et le contact
 *  retenu, nommé depuis HubSpot. C'est ce tableau qui répond à « est-ce bien de cette
 *  personne qu'il s'agit ? ». */
function Rapprochement({ apercu }: { apercu: Apercu }) {
  const connus = useIntervenants();
  const intervenants = apercu.intervenants ?? [];
  if (intervenants.length === 0) return null;

  return (
    <Card>
      <CardHeader titre="Intervenants rapprochés" />
      <Table>
        <thead>
          <tr>
            <Th>Nom écrit dans le phasage</Th>
            <Th>Contact HubSpot retenu</Th>
          </tr>
        </thead>
        <tbody>
          {intervenants.map((intervenant) => (
            <Tr key={intervenant.hubspot_contact_id}>
              <Td className="font-medium text-ink">{intervenant.nom_document}</Td>
              <Td>{libelleContact(intervenant.hubspot_contact_id, connus.data?.items)}</Td>
            </Tr>
          ))}
        </tbody>
      </Table>
    </Card>
  );
}

/** Totaux calculés (MET-06) : ce sont EUX que le contrôle de cohérence a
 *  confrontés à la transaction, d'où leur place dans l'aperçu. */
function Totaux({
  payload,
  nomContact,
}: {
  payload: EtudeJsonPayload;
  nomContact: (hubspotContactId: string) => string;
}) {
  const parIntervenant = payload.totaux?.jeh_par_intervenant ?? [];
  return (
    <Card>
      <CardHeader titre="Totaux" />
      <dl className="grid gap-4 px-4 py-4 sm:grid-cols-2 [&_dd]:text-xl [&_dd]:font-semibold">
        <Donnee libelle="Prix total des phases">
          {formaterEuros(payload.totaux?.prix_total)}
        </Donnee>
        <Donnee libelle="Nombre total de JEH">
          {formaterNombre(payload.totaux?.nb_jeh_total)}
        </Donnee>
      </dl>
      {parIntervenant.length > 0 && (
        <CardBody className="border-t border-line">
          <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
            JEH par intervenant
          </h3>
          <ul className="space-y-1 text-sm">
            {parIntervenant.map((entree, index) => (
              <li key={entree.hubspot_contact_id || index}>
                {nomContact(entree.hubspot_contact_id)} ·{" "}
                <span className="tabular-nums">{formaterNombre(entree.nb_jeh)} JEH</span>
              </li>
            ))}
          </ul>
        </CardBody>
      )}
    </Card>
  );
}
