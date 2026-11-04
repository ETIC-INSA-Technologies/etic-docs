import { useIntervenants } from "../hooks/useEtudes";
import { formaterEuros, formaterNombre } from "../lib/format";
import { libelleContact } from "../lib/intervenants";
import type {
  ApercuPhasage as Apercu,
  EtudeJsonPayload,
  ResultatAnalyse,
} from "../types/api";
import { Card, CardBody, CardHeader, Donnee } from "./Card";
import { CarteElements, CarteSynthese, TableauPhases } from "./ContenuEtude";

/**
 * PHA-06 — l'aperçu d'une analyse prête : ce que la confirmation ÉCRIRA.
 *
 * `apercu.json_etude` n'est pas un résumé du résultat, c'est le payload complet
 * tel qu'il serait persisté, champs calculés compris. L'écran le montre donc
 * vraiment — synthèse, phases avec leurs semaines, leurs intervenants et leurs JEH,
 * livrables, éléments à fournir par le client, totaux — avec les mêmes blocs que
 * l'onglet « Contenu de l'étude », qu'il remplacera. Les intervenants y sont nommés
 * depuis HubSpot, comme partout ailleurs (MET-18).
 */
export function ApercuPhasage({ apercu }: { apercu: Apercu }) {
  const payload = apercu.json_etude;
  const connus = useIntervenants();
  const nomContact = (id: string) => libelleContact(id, connus.data?.items);

  return (
    <div className="space-y-4">
      <CarteSynthese payload={payload} />
      <TableauPhases payload={payload} nomContact={nomContact} signalerSansIntervenant />
      <Totaux payload={payload} nomContact={nomContact} />
      <CarteElements payload={payload} />
    </div>
  );
}

/**
 * PHA-10 — l'aperçu d'une analyse INCOMPLÈTE : le JSON d'étude ne se calcule pas encore, il
 * n'y a donc ni totaux ni payload, seulement le résultat que le document a donné, trous
 * compris (un nombre de JEH ou des semaines manquants s'affichent « — »). La liste « À
 * compléter » dit ce qu'il reste à saisir.
 */
export function ApercuResultat({ resultat }: { resultat: ResultatAnalyse }) {
  const connus = useIntervenants();
  const nomContact = (id: string) => libelleContact(id, connus.data?.items);
  // Même forme que le payload que les blocs de l'étude savent lire, sans ce qui se calcule.
  const payload = resultat as unknown as EtudeJsonPayload;

  return (
    <div className="space-y-4">
      <CarteSynthese payload={payload} />
      <TableauPhases payload={payload} nomContact={nomContact} />
      <CarteElements payload={payload} />
    </div>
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
