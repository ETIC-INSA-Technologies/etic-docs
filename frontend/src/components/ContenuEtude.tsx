import type { ElementEtude, EtudeJsonPayload } from "../types/api";
import { formaterDate, formaterEuros, formaterNombre } from "../lib/format";
import { Badge } from "./Badge";
import { Card, CardBody, CardHeader, Donnee } from "./Card";
import { Table, Td, Th, Tr } from "./Table";

/**
 * Blocs de lecture d'un JSON d'étude, communs à l'onglet « Contenu de l'étude » et à
 * l'aperçu d'une analyse de phasage : l'aperçu montre ce que la confirmation écrira, il doit
 * donc se lire exactement comme ce qu'il remplacera.
 */

/** Colonne chiffrée : alignée à droite sur toute sa hauteur (en-tête, lignes, total). */
export const NUMERIQUE = "text-right tabular-nums whitespace-nowrap";

type Phase = NonNullable<EtudeJsonPayload["phases"]>[number];

export function CarteSynthese({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Synthèse" />
      <CardBody>
        {/* Les retours à la ligne du texte sont gardés : les objectifs d'une CC en ont un par
            objectif (GEN-20), et un phasage peut en écrire. */}
        <dl className="max-w-prose space-y-4 text-pretty whitespace-pre-line">
          <Donnee libelle="Description">{payload.synthese?.description || "—"}</Donnee>
          <Donnee libelle="Objectifs de l'étude">{payload.synthese?.objectifs || "—"}</Donnee>
          <Donnee libelle="Limites de l'étude">{payload.synthese?.limites || "—"}</Donnee>
        </dl>
      </CardBody>
    </Card>
  );
}

/**
 * Phases, avec leurs intervenants, leurs JEH et leur planning.
 *
 * Une phase planifiée en semaines a ses dates calculées depuis la signature : vides tant
 * que l'étude n'est pas signée, d'où les semaines montrées à part.
 *
 * `nomContact` nomme un intervenant depuis HubSpot. `signalerSansIntervenant` : dans un
 * aperçu, une phase sans répartition est à vérifier ; dans l'étude, c'est l'état normal tant
 * qu'aucun phasage n'est appliqué.
 */
export function TableauPhases({
  payload,
  nomContact,
  avecTotal = false,
  signalerSansIntervenant = false,
}: {
  payload: EtudeJsonPayload;
  nomContact: (hubspotContactId: string) => string;
  avecTotal?: boolean;
  signalerSansIntervenant?: boolean;
}) {
  const phases = payload.phases ?? [];
  return (
    <Card>
      <CardHeader titre="Phases" />
      {phases.length === 0 ? (
        <p className="px-4 py-4 text-sm text-muted">Aucune phase renseignée.</p>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>#</Th>
              <Th>Titre</Th>
              <Th className={NUMERIQUE}>Nb JEH</Th>
              <Th className={NUMERIQUE}>Prix JEH</Th>
              <Th className={NUMERIQUE}>Prix de phase</Th>
              <Th>Semaines</Th>
              <Th>Période</Th>
            </tr>
          </thead>
          <tbody>
            {phases.map((phase, index) => (
              <Tr key={phase.numero ?? index}>
                <Td className="font-mono">{formaterNombre(phase.numero)}</Td>
                <Td className="font-medium text-ink">
                  {phase.titre || "—"}
                  {phase.offerte && (
                    <span className="ml-2">
                      <Badge ton="ok">Offerte</Badge>
                    </span>
                  )}
                  {phase.optionnelle && (
                    <span className="ml-2">
                      <Badge ton="info">Option</Badge>
                    </span>
                  )}
                  <IntervenantsPhase
                    intervenants={phase.intervenants}
                    nomContact={nomContact}
                    signalerSansIntervenant={signalerSansIntervenant}
                  />
                </Td>
                <Td className={NUMERIQUE}>{formaterNombre(phase.nb_jeh)}</Td>
                <Td className={NUMERIQUE}>{formaterEuros(phase.prix_jeh)}</Td>
                <Td className={`bg-canvas/60 font-medium ${NUMERIQUE}`}>
                  {formaterEuros(phase.prix_phase)}
                </Td>
                <Td className="whitespace-nowrap tabular-nums">
                  {formaterSemaines(phase.semaine_debut, phase.semaine_fin)}
                </Td>
                <Td className="whitespace-nowrap text-muted">
                  {phase.date_debut || phase.date_fin
                    ? `${formaterDate(phase.date_debut)} → ${formaterDate(phase.date_fin)}`
                    : "—"}
                </Td>
              </Tr>
            ))}
          </tbody>
          {avecTotal && (
            // Dernière ligne de la carte : pas de filet sous le total.
            <tfoot className="font-semibold text-ink [&_td]:border-b-0">
              <tr>
                <Td />
                <Td>Total</Td>
                <Td className={NUMERIQUE}>{formaterNombre(payload.totaux?.nb_jeh_total)}</Td>
                <Td />
                <Td className={`bg-canvas/60 ${NUMERIQUE}`}>
                  {formaterEuros(payload.totaux?.prix_total)}
                </Td>
                <Td />
                <Td />
              </tr>
            </tfoot>
          )}
        </Table>
      )}
    </Card>
  );
}

/** Semaines d'une phase : « S1–S4 », « S3 » pour une seule, « — » si aucune. Le JSON d'étude
 *  ne porte jamais une semaine sans l'autre. */
function formaterSemaines(
  debut: number | null | undefined,
  fin: number | null | undefined,
): string {
  if (debut == null || fin == null) return "—";
  return debut === fin ? `S${debut}` : `S${debut}–S${fin}`;
}

function IntervenantsPhase({
  intervenants,
  nomContact,
  signalerSansIntervenant,
}: {
  intervenants: Phase["intervenants"];
  nomContact: (hubspotContactId: string) => string;
  signalerSansIntervenant: boolean;
}) {
  if (!intervenants || intervenants.length === 0) {
    return signalerSansIntervenant ? (
      <p className="mt-1 text-xs font-normal text-muted">Aucun intervenant sur cette phase.</p>
    ) : null;
  }
  return (
    <ul className="mt-1 space-y-0.5 text-xs font-normal text-muted">
      {intervenants.map((intervenant, index) => (
        <li key={intervenant.hubspot_contact_id || index}>
          {nomContact(intervenant.hubspot_contact_id)} · {formaterNombre(intervenant.nb_jeh)} JEH
        </li>
      ))}
    </ul>
  );
}

export function CarteElements({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Livrables et éléments à fournir" />
      <CardBody className="grid gap-6 md:grid-cols-2">
        <ListeElements
          titre="Livrables"
          elements={payload.livrables}
          vide="Sans livrable client."
        />
        <ListeElements
          titre="Éléments à fournir par le client"
          elements={payload.elements_client}
          vide="Aucun élément renseigné."
        />
      </CardBody>
    </Card>
  );
}

/** Phases d'un élément à fournir par le client (GEN-16) : « Phases 1, 3 », ou l'absence dite. */
function phasesDeRattachement(phases: readonly number[] | undefined): string {
  if (!phases || phases.length === 0) return "Aucune phase de rattachement.";
  const numeros = phases.map(formaterNombre).join(", ");
  return phases.length === 1 ? `Phase ${numeros}` : `Phases ${numeros}`;
}

function ListeElements({
  titre,
  elements,
  vide,
}: {
  titre: string;
  elements: ElementEtude[] | undefined;
  /** Ce qui s'affiche quand la liste est vide. */
  vide: string;
}) {
  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">{titre}</h3>
      {!elements || elements.length === 0 ? (
        <p className="text-sm text-muted">{vide}</p>
      ) : (
        <ul className="space-y-2">
          {elements.map((element, index) => (
            <li key={index} className="rounded-md border border-line px-3 py-2 text-sm">
              <p className="font-medium text-ink">{element.nom || `Élément ${index + 1}`}</p>
              {element.fonctionnalites && (
                <p className="mt-0.5 text-xs text-muted">{element.fonctionnalites}</p>
              )}
              {element.utilisation && (
                <p className="text-xs text-muted">Utilisation : {element.utilisation}</p>
              )}
              {element.ressources && (
                <p className="text-xs text-muted">Ressources : {element.ressources}</p>
              )}
              {element.format && <p className="text-xs text-muted">Format : {element.format}</p>}
              {"phase" in element && (
                <p className="text-xs text-muted">
                  {element.phase == null
                    ? "Aucune phase de rattachement."
                    : `Phase ${formaterNombre(element.phase)}`}
                </p>
              )}
              {"phases" in element && (
                <p className="text-xs text-muted">{phasesDeRattachement(element.phases)}</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
