import type { ApercuPhasage as Apercu, ElementEtude, EtudeJsonPayload } from "../types/api";
import { formaterDate, formaterEuros, formaterNombre } from "../lib/format";
import { Badge } from "./Badge";
import { Card, CardBody, CardHeader, Donnee } from "./Card";
import { Table, Td, Th, Tr } from "./Table";

/**
 * PHA-06 — l'aperçu d'une analyse prête : ce que la confirmation ÉCRIRA.
 *
 * `apercu.json_etude` n'est pas un résumé du résultat, c'est le payload complet
 * tel qu'il serait persisté, champs calculés compris. L'écran le montre donc
 * vraiment — synthèse, phases avec leurs intervenants et leurs JEH, livrables,
 * éléments à fournir par le client, totaux — plutôt qu'un décompte rassurant :
 * c'est la dernière occasion de voir ce que l'IA a lu avant que cela ne devienne
 * la source des documents contractuels.
 *
 * Une seule chose y est montrée qui n'ira PAS dans le JSON : le nom que le
 * document donne à chaque intervenant rapproché. Le JSON ne porte que des
 * identifiants de contacts (MET-18, NFR-05) — sans ces noms, personne ne peut
 * vérifier que le rapprochement de PHA-04 a désigné les bonnes personnes.
 */
export function ApercuPhasage({ apercu }: { apercu: Apercu }) {
  const payload = apercu.json_etude;
  const noms = new Map(
    (apercu.intervenants ?? []).map((intervenant) => [
      intervenant.hubspot_contact_id,
      intervenant.nom_document,
    ]),
  );

  return (
    <div className="space-y-4">
      <Rapprochement apercu={apercu} />
      <Synthese payload={payload} />
      <PhasesApercu payload={payload} noms={noms} />
      <Totaux payload={payload} noms={noms} />
      <Elements payload={payload} />
    </div>
  );
}

/** Le rapprochement lui-même (PHA-04) : le nom lu dans le document, et le contact
 *  retenu. C'est ce tableau qui répond à « est-ce bien de cette personne qu'il
 *  s'agit ? », question à laquelle un identifiant seul ne répond pas. */
function Rapprochement({ apercu }: { apercu: Apercu }) {
  const intervenants = apercu.intervenants ?? [];
  if (intervenants.length === 0) return null;

  return (
    <Card>
      <CardHeader
        titre="Intervenants rapprochés"
        description="Chaque nom écrit dans le phasage a été rapproché d'un contact « Intervenant.e » de la transaction. Le nom ne sera pas enregistré : le JSON d'étude ne porte que l'identifiant du contact."
      />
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
              <Td className="font-mono">{intervenant.hubspot_contact_id}</Td>
            </Tr>
          ))}
        </tbody>
      </Table>
    </Card>
  );
}

function Synthese({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Synthèse" />
      <CardBody>
        <dl className="max-w-prose space-y-4 text-pretty">
          <Donnee libelle="Description">{payload.synthese?.description || "—"}</Donnee>
          <Donnee libelle="Objectifs de l'étude">{payload.synthese?.objectifs || "—"}</Donnee>
          <Donnee libelle="Limites de l'étude">{payload.synthese?.limites || "—"}</Donnee>
        </dl>
      </CardBody>
    </Card>
  );
}

/** Colonne chiffrée : alignée à droite sur toute sa hauteur, comme dans la vue
 *  de l'étude — l'aperçu doit se lire comme ce qu'il remplacera. */
const NUMERIQUE = "text-right tabular-nums whitespace-nowrap";

function PhasesApercu({
  payload,
  noms,
}: {
  payload: EtudeJsonPayload;
  noms: Map<string, string>;
}) {
  const phases = payload.phases ?? [];
  return (
    <Card>
      <CardHeader
        titre="Phases"
        description="Prix de phase et totaux sont calculés par le serveur depuis le nombre de JEH et le prix du JEH ; ils ne sont pas extraits du document."
        actions={<Badge ton="neutre">{`${phases.length} phase${phases.length > 1 ? "s" : ""}`}</Badge>}
      />
      {phases.length === 0 ? (
        <p className="px-4 py-4 text-sm text-muted">Aucune phase.</p>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>#</Th>
              <Th>Titre et intervenants</Th>
              <Th className={NUMERIQUE}>Nb JEH</Th>
              <Th className={NUMERIQUE}>Prix JEH</Th>
              <Th className={NUMERIQUE}>Prix de phase</Th>
              <Th>Période</Th>
            </tr>
          </thead>
          <tbody>
            {phases.map((phase, index) => (
              <Tr key={phase.numero ?? index}>
                <Td className="font-mono">{formaterNombre(phase.numero)}</Td>
                <Td className="font-medium text-ink">
                  {phase.titre || "—"}
                  <IntervenantsPhase intervenants={phase.intervenants} noms={noms} />
                </Td>
                <Td className={NUMERIQUE}>{formaterNombre(phase.nb_jeh)}</Td>
                <Td className={NUMERIQUE}>{formaterEuros(phase.prix_jeh)}</Td>
                <Td className={`bg-canvas/60 font-medium ${NUMERIQUE}`}>
                  {formaterEuros(phase.prix_phase)}
                </Td>
                <Td className="whitespace-nowrap text-muted">
                  {phase.date_debut || phase.date_fin
                    ? `${formaterDate(phase.date_debut)} → ${formaterDate(phase.date_fin)}`
                    : "—"}
                </Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      )}
    </Card>
  );
}

/** Intervenants d'une phase : le nom lu dans le document, l'identifiant retenu,
 *  et les JEH de chacun sur cette phase. Une phase sans répartition le dit —
 *  ici, contrairement à la vue de l'étude, c'est une information à vérifier. */
function IntervenantsPhase({
  intervenants,
  noms,
}: {
  intervenants: NonNullable<EtudeJsonPayload["phases"]>[number]["intervenants"];
  noms: Map<string, string>;
}) {
  if (!intervenants || intervenants.length === 0) {
    return <p className="mt-1 text-xs font-normal text-muted">Aucun intervenant sur cette phase.</p>;
  }
  return (
    <ul className="mt-1 space-y-0.5 text-xs font-normal text-muted">
      {intervenants.map((intervenant, index) => (
        <li key={intervenant.hubspot_contact_id || index}>
          {noms.get(intervenant.hubspot_contact_id) ?? (
            <span className="font-mono">{intervenant.hubspot_contact_id}</span>
          )}{" "}
          · {formaterNombre(intervenant.nb_jeh)} JEH
        </li>
      ))}
    </ul>
  );
}

/** Totaux calculés (MET-06) : ce sont EUX que le contrôle de cohérence a
 *  confrontés à la transaction, d'où leur place dans l'aperçu. */
function Totaux({ payload, noms }: { payload: EtudeJsonPayload; noms: Map<string, string> }) {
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
                {noms.get(entree.hubspot_contact_id) ?? (
                  <span className="font-mono">{entree.hubspot_contact_id}</span>
                )}{" "}
                · <span className="tabular-nums">{formaterNombre(entree.nb_jeh)} JEH</span>
              </li>
            ))}
          </ul>
        </CardBody>
      )}
    </Card>
  );
}

function Elements({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Livrables et éléments à fournir" />
      <CardBody className="grid gap-6 md:grid-cols-2">
        <ListeElements titre="Livrables" elements={payload.livrables} />
        <ListeElements titre="Éléments à fournir par le client" elements={payload.elements_client} />
      </CardBody>
    </Card>
  );
}

function ListeElements({
  titre,
  elements,
}: {
  titre: string;
  elements: ElementEtude[] | undefined;
}) {
  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">{titre}</h3>
      {!elements || elements.length === 0 ? (
        <p className="text-sm text-muted">Aucun élément.</p>
      ) : (
        <ul className="space-y-2">
          {elements.map((element, index) => (
            <li key={index} className="rounded-md border border-line px-3 py-2 text-sm">
              <p className="font-medium text-ink">{element.nom || `Élément ${index + 1}`}</p>
              {element.fonctionnalites && (
                <p className="mt-0.5 text-xs text-muted">{element.fonctionnalites}</p>
              )}
              {element.format && <p className="text-xs text-muted">Format : {element.format}</p>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
