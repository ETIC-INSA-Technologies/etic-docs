import {
  DetailItem,
  DetailList,
  SectionCard,
  StatGrid,
  StatTile,
  formaterMontant,
  formaterNombre,
} from "@etic-insa/ui";
import { useNomContact } from "../hooks/useEtudes";
import { objectifsDuJson, TYPES_CLIENT } from "../lib/conventionCadre";
import type { ParcoursAnalyse } from "../lib/phasage";
import type { ApercuPhasage as Apercu, EtudeJsonPayload, ResultatAnalyse } from "../types/api";
import { CarteElements, CarteSynthese, TableauPhases } from "./ContenuEtude";

/**
 * PHA-06 — le résultat d'une analyse prête : ce que la confirmation ÉCRIRA.
 *
 * `apercu.json_etude` n'est pas un résumé du résultat, c'est le payload complet tel qu'il
 * serait persisté, champs calculés compris. L'écran le montre donc vraiment — synthèse,
 * phases avec leurs semaines, leurs intervenants et leurs JEH, livrables, éléments à fournir
 * par le client, totaux — avec les mêmes blocs que l'aperçu de l'étude, qu'il remplacera. Les
 * intervenants y sont nommés depuis HubSpot, comme partout ailleurs (MET-18).
 *
 * L'analyse d'une CC n'écrit que la synthèse et le type de client (§5.6) — ni phase, ni
 * livrable, ni montant : son parcours a son aperçu.
 */
export function ApercuPhasage({ apercu, parcours }: { apercu: Apercu; parcours: ParcoursAnalyse }) {
  if (parcours.conventionCadre) return <ApercuConventionCadre payload={apercu.json_etude} />;
  return <ApercuEtude payload={apercu.json_etude} />;
}

/** L'aperçu d'une convention cadre : sa description, ses objectifs — un par ligne du JSON,
 *  chacun une puce du document — et son type de client. */
function ApercuConventionCadre({ payload }: { payload: EtudeJsonPayload }) {
  const objectifs = objectifsDuJson(payload.synthese?.objectifs);
  const typeClient = TYPES_CLIENT.find((type) => type.valeur === payload.type_client);

  return (
    <SectionCard titre="Synthèse">
      <DetailList disposition="pile" className="max-w-prose text-pretty">
        <DetailItem libelle="Description">
          {payload.synthese?.description && (
            <span className="whitespace-pre-line">{payload.synthese.description}</span>
          )}
        </DetailItem>
        <DetailItem libelle="Objectifs">
          {objectifs.length > 0 && (
            <ul className="list-disc space-y-1 pl-5">
              {objectifs.map((objectif, rang) => (
                <li key={rang}>{objectif}</li>
              ))}
            </ul>
          )}
        </DetailItem>
        <DetailItem libelle="Type de client">{typeClient?.libelle ?? "Non précisé"}</DetailItem>
      </DetailList>
    </SectionCard>
  );
}

function ApercuEtude({ payload }: { payload: EtudeJsonPayload }) {
  const nomContact = useNomContact();

  return (
    <div className="flex flex-col gap-4">
      <Totaux payload={payload} nomContact={nomContact} />
      <TableauPhases payload={payload} nomContact={nomContact} signalerSansIntervenant />
      <CarteSynthese payload={payload} />
      <CarteElements payload={payload} />
    </div>
  );
}

/**
 * PHA-10 — le résultat d'une analyse INCOMPLÈTE : le JSON d'étude ne se calcule pas encore,
 * il n'y a donc ni totaux ni payload, seulement le résultat que le document a donné, trous
 * compris (un nombre de JEH ou des semaines manquants s'affichent « — »). La liste « À
 * compléter » dit ce qu'il reste à saisir.
 */
export function ApercuResultat({ resultat }: { resultat: ResultatAnalyse }) {
  const nomContact = useNomContact();
  // Même forme que le payload que les blocs de l'étude savent lire, sans ce qui se calcule.
  const payload = resultat as unknown as EtudeJsonPayload;

  return (
    <div className="flex flex-col gap-4">
      <TableauPhases payload={payload} nomContact={nomContact} />
      <CarteSynthese payload={payload} />
      <CarteElements payload={payload} />
    </div>
  );
}

/** Totaux calculés (MET-06) : ce sont EUX que le contrôle de cohérence a confrontés à la
 *  transaction, d'où leur place en tête du résultat. */
function Totaux({
  payload,
  nomContact,
}: {
  payload: EtudeJsonPayload;
  nomContact: (hubspotContactId: string) => string;
}) {
  const parIntervenant = payload.totaux?.jeh_par_intervenant ?? [];
  return (
    <div className="flex flex-col gap-4">
      <StatGrid largeurMin="11rem">
        <StatTile
          libelle="Prix total des phases"
          valeur={formaterMontant(payload.totaux?.prix_total)}
        />
        <StatTile
          libelle="Nombre total de JEH"
          valeur={formaterNombre(payload.totaux?.nb_jeh_total)}
        />
      </StatGrid>
      {parIntervenant.length > 0 && (
        <SectionCard titre="JEH par intervenant">
          <ul className="flex flex-col gap-1 text-sm">
            {parIntervenant.map((entree, index) => (
              <li key={entree.hubspot_contact_id || index}>
                {nomContact(entree.hubspot_contact_id)} ·{" "}
                <span className="tabular-nums">{formaterNombre(entree.nb_jeh)} JEH</span>
              </li>
            ))}
          </ul>
        </SectionCard>
      )}
    </div>
  );
}
